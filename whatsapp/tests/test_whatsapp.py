"""WhatsApp: connecting the number, what Meta tells and how it becomes cards, writing back, files, and who sees what.
Meta is played by `Meta`, which takes the place of the opener that makes the requests."""

import hashlib
import hmac
import io
import json
import urllib.error
from datetime import timedelta
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import OperationalError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from arquivos.models import Arquivo
from atendimento import servicos as atendimento
from contatos import servicos as contatos
from contatos.models import Contato
from organizacoes.models import RegistroDeAuditoria
from trabalho.models import Card, Evento
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin
from whatsapp import envio, grafo, midias, prontos, recebimento, servicos, telefones
from whatsapp.models import Conta, Conversa, Mensagem

NUMERO, WABA, SEGREDO = "106540352242922", "102290129340398", "segredo-do-app"
MARTA, MARTA_ID = "551198887766", "BR.13491208655302741918"

LEMBRETE = {
    "name": "lembrete",
    "status": "APPROVED",
    "category": "UTILITY",
    "language": "pt_BR",
    "parameter_format": "POSITIONAL",
    "components": [
        {"type": "HEADER", "format": "TEXT", "text": "Padaria"},
        {"type": "BODY", "text": "Olá, {{1}}! Seu pedido fica pronto {{2}}."},
        {"type": "FOOTER", "text": "Equipe da padaria"},
        {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": "Combinado"}]},
    ],
}


class Resposta(io.BytesIO):
    status = 200


class Meta:
    """Answers as the Graph API, and keeps what it was asked."""

    def __init__(self):
        self.pedidos = []
        self.modelos = [LEMBRETE]
        self.erro = None  # (HTTP status, Meta's code, message), or an exception
        self.arquivos = {}
        self.enviadas = 0
        self.wa_id = None

    def open(self, pedido, timeout=None):
        partes = urlsplit(pedido.full_url)
        corpo = json.loads(pedido.data) if pedido.data else None
        self.pedidos.append((pedido.get_method(), partes.path, parse_qs(partes.query), corpo, pedido.get_header("Authorization")))
        if isinstance(self.erro, Exception):
            raise self.erro
        if self.erro:
            status, codigo, mensagem = self.erro
            problema = json.dumps({"error": {"message": mensagem, "code": codigo}}).encode()
            raise urllib.error.HTTPError(pedido.full_url, status, "erro", {}, io.BytesIO(problema))
        return Resposta(self.responder(partes, corpo))

    def responder(self, partes, corpo):
        if partes.netloc == "lookaside.example":
            return self.arquivos[partes.path.strip("/")][0]
        ultimo = partes.path.rsplit("/", 1)[-1]
        if ultimo == "messages":
            self.enviadas += 1
            para = corpo.get("to", "").lstrip("+")
            pessoa = {"input": para, "wa_id": self.wa_id or para} if para else {"input": corpo["recipient"], "user_id": corpo["recipient"]}
            dados = {"contacts": [pessoa], "messages": [{"id": f"wamid.enviada{self.enviadas}"}]}
        elif ultimo == "message_templates":
            dados = {"data": self.modelos, "paging": {"cursors": {"after": "x"}}}
        elif ultimo == "subscribed_apps":
            dados = {"success": True}
        elif ultimo in self.arquivos:
            conteudo, tipo = self.arquivos[ultimo]
            dados = {"url": f"https://lookaside.example/{ultimo}", "mime_type": tipo, "file_size": len(conteudo)}
        else:
            dados = {"id": ultimo, "display_phone_number": "+55 11 5555-0100", "verified_name": "Padaria da Vila"}
        return json.dumps(dados).encode()


class ComMeta(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.organizacao.estado_dos_modulos = {"whatsapp": True, "atendimento": True, "contatos": True, "arquivos": True}
        self.organizacao.save()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        self.fluxo = fluxo(self.organizacao, self.ana, nome="Atendimento", colunas=("Novos", "Em atendimento"))
        self.coluna = self.fluxo.colunas.order_by("ordem").first()
        self.meta = Meta()
        for alvo, falso in ((grafo, "_abridor"), (grafo.saida, "verificar")):
            remendo = mock.patch.object(alvo, falso, self.meta if falso == "_abridor" else lambda url: None)
            remendo.start()
            self.addCleanup(remendo.stop)

    def conectar(self, coluna=True):
        self.conta = servicos.conectar(
            self.organizacao, numero_id=NUMERO, conta_id=WABA, token="token-da-meta", segredo=SEGREDO, por=self.ana
        )
        if coluna:
            servicos.configurar(self.conta, coluna=self.coluna, lider=self.bia, pais="55", por=self.ana)
        self.meta.pedidos.clear()
        return self.conta

    def aviso(self, valor, *, assinatura=None, numero_id=NUMERO, campo="messages"):
        """Meta tells something, signed. Returns the response."""
        valor = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": numero_id}, **valor}
        corpo = json.dumps({"object": "whatsapp_business_account", "entry": [{"id": WABA, "changes": [{"field": campo, "value": valor}]}]})
        certa = "sha256=" + hmac.new(SEGREDO.encode(), corpo.encode(), hashlib.sha256).hexdigest()
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                reverse("whatsapp-geral:avisos", args=[self.conta.chave]),
                corpo,
                content_type="application/json",
                headers={"X-Hub-Signature-256": certa if assinatura is None else assinatura},
            )

    def chega(self, texto="Bom dia!", *, wamid="wamid.1", de=MARTA, de_id=MARTA_ID, nome="Marta Lopes", quando=None, **resto):
        """A person writes. `resto` replaces the text with another kind of message."""
        mensagem = {"id": wamid, "timestamp": str(int((quando or timezone.now()).timestamp()))}
        mensagem.update(resto or {"type": "text", "text": {"body": texto}})
        pessoa = {"profile": {"name": nome}}
        if de:
            mensagem["from"], pessoa["wa_id"] = de, de
        if de_id:
            mensagem["from_user_id"], pessoa["user_id"] = de_id, de_id
        resposta = self.aviso({"contacts": [pessoa], "messages": [mensagem]})
        self.assertEqual(resposta.status_code, 200)
        return Mensagem.objects.filter(wamid=wamid).first()

    def status(self, situacao, wamid="wamid.enviada1", **resto):
        return self.aviso({"statuses": [{"id": wamid, "status": situacao, "timestamp": "1750091045", "recipient_id": MARTA, **resto}]})

    def url(self, card):
        return reverse("whatsapp:conversa", args=[self.organizacao.slug, card.numero])


class ConectarTestes(ComMeta):
    def setUp(self):
        super().setUp()
        self.pagina = reverse("whatsapp:configurar", args=[self.organizacao.slug])
        self.client.force_login(self.ana)

    def test_conectar_pela_pagina(self):
        self.assertContains(self.client.get(self.pagina), "Conectar o número")
        dados = {"numero_id": NUMERO, "conta_id": WABA, "token": " token-da-\n meta ", "segredo": SEGREDO}
        resposta = self.client.post(reverse("whatsapp:conectar", args=[self.organizacao.slug]), dados)
        self.assertRedirects(resposta, self.pagina)
        conta = Conta.objects.get()
        self.assertEqual((conta.token, conta.numero, conta.nome), ("token-da-meta", "+55 11 5555-0100", "Padaria da Vila"))
        feitos = [(metodo, caminho) for metodo, caminho, *_resto in self.meta.pedidos]
        self.assertEqual(
            feitos,
            [("GET", f"/v27.0/{NUMERO}"), ("POST", f"/v27.0/{WABA}/subscribed_apps"), ("GET", f"/v27.0/{WABA}/message_templates")],
        )
        prova = hmac.new(SEGREDO.encode(), b"token-da-meta", hashlib.sha256).hexdigest()
        for _metodo, _caminho, parametros, _corpo, autorizacao in self.meta.pedidos:
            self.assertEqual((parametros["appsecret_proof"], autorizacao), ([prova], "Bearer token-da-meta"))
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, servicos.endereco_dos_avisos(conta))
        self.assertContains(pagina, conta.codigo_de_verificacao)
        self.assertContains(pagina, "lembrete")
        self.assertNotContains(pagina, "token-da-meta")
        self.assertNotContains(pagina, SEGREDO)
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="whatsapp_conectado").exists())

        # blank keeps the token and the secret; another number closes the 24-hour windows
        Conversa.objects.create(
            conta=conta, contato=contatos.criar_contato(self.organizacao, {"nome": "Marta"}), telefone=MARTA,
            janela_ate=timezone.now() + timedelta(hours=5),
        )
        self.client.post(
            reverse("whatsapp:conectar", args=[self.organizacao.slug]), {"numero_id": "999999", "conta_id": WABA, "token": "", "segredo": ""}
        )
        conta.refresh_from_db()
        self.assertEqual((conta.numero_id, conta.token, conta.segredo), ("999999", "token-da-meta", SEGREDO))
        self.assertFalse(conta.conversas.get().aberta)

    def test_conexao_que_a_meta_recusa_nao_muda_nada(self):
        url = reverse("whatsapp:conectar", args=[self.organizacao.slug])
        dados = {"numero_id": NUMERO, "conta_id": WABA, "token": "vencido", "segredo": SEGREDO}
        self.meta.erro = (401, 190, "Error validating access token")
        self.assertContains(self.client.post(url, dados), "O token de acesso venceu ou foi revogado")
        self.meta.erro = (400, 100, "Unsupported get request")
        self.assertContains(self.client.post(url, dados), "Unsupported get request (código 100)")
        self.meta.erro = urllib.error.URLError("fora do ar")
        self.assertContains(self.client.post(url, dados), "Não consegui falar com o WhatsApp")
        self.assertContains(self.client.post(url, {**dados, "numero_id": "+55 11"}), "Só números")
        self.assertFalse(Conta.objects.exists())
        with self.assertRaises(ValidationError):
            servicos.conectar(self.organizacao, numero_id=NUMERO, conta_id=WABA)

    def test_so_administradores_configuram(self):
        self.conectar()
        self.client.force_login(self.bia)
        for nome in ("configurar", "conectar", "atualizar_modelos", "desconectar"):
            url = reverse(f"whatsapp:{nome}", args=[self.organizacao.slug])
            self.assertEqual(self.client.post(url).status_code, 403, nome)
        self.assertTrue(Conta.objects.exists())

    def test_destino_e_modelos_pela_pagina(self):
        self.conectar(coluna=False)
        self.assertContains(self.client.get(self.pagina), "Escolha a coluna dos cards novos")
        self.client.post(self.pagina, {"coluna": self.coluna.pk, "lider": self.bia.pk, "pais": "351"})
        self.conta.refresh_from_db()
        self.assertEqual((self.conta.coluna, self.conta.lider, self.conta.pais), (self.coluna, self.bia, "351"))
        self.assertNotContains(self.client.get(self.pagina), "Escolha a coluna dos cards novos")
        self.assertContains(self.client.post(self.pagina, {"pais": "abc"}), "errorlist")
        with self.assertRaises(ValueError):
            outra, dono = organizacao_com_admin("outra", "dono@example.com")
            coluna = fluxo(outra, dono, nome="Deles", colunas=("A",)).colunas.get()
            servicos.configurar(self.conta, coluna=coluna, lider=None, pais="55")

        self.meta.modelos = [{**LEMBRETE, "name": "outro"}]
        atualizar = reverse("whatsapp:atualizar_modelos", args=[self.organizacao.slug])
        self.assertContains(self.client.post(atualizar, follow=True), "Lista de modelos atualizada")
        self.meta.erro = (400, 10, "Permission denied")
        self.assertContains(self.client.post(atualizar, follow=True), "não tem permissão para isto")
        self.conta.refresh_from_db()
        self.assertEqual([modelo["nome"] for modelo in self.conta.modelos], ["outro"])

    def test_desconectar_deixa_as_mensagens_nos_cards(self):
        self.conectar()
        recebida = self.chega()
        self.client.post(reverse("whatsapp:desconectar", args=[self.organizacao.slug]))
        self.assertFalse(Conta.objects.exists() or Conversa.objects.exists())
        recebida.refresh_from_db()
        self.assertEqual((recebida.texto, recebida.conversa), ("Bom dia!", None))
        pagina = self.client.get(self.url(recebida.card))
        self.assertContains(pagina, "Bom dia!")
        self.assertContains(pagina, "não tem um número do WhatsApp conectado")
        self.assertEqual(self.client.post(self.url(recebida.card), {"texto": "Oi"}).status_code, 403)


class AvisosTestes(ComMeta):
    def test_conferencia_do_endereco(self):
        self.conectar()
        url = reverse("whatsapp-geral:avisos", args=[self.conta.chave])
        dados = {"hub.mode": "subscribe", "hub.challenge": "1158201444", "hub.verify_token": self.conta.codigo_de_verificacao}
        resposta = self.client.get(url, dados)
        self.assertEqual((resposta.content, resposta["Content-Type"]), (b"1158201444", "text/plain"))
        self.assertEqual(self.client.get(url, {**dados, "hub.verify_token": "outro"}).status_code, 403)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(reverse("whatsapp-geral:avisos", args=["nada"])).status_code, 404)

    def test_so_o_que_a_meta_assinou(self):
        self.conectar()
        valor = {"messages": [{"id": "wamid.x", "from": MARTA, "type": "text", "text": {"body": "Oi"}}]}
        for assinatura in ("", "sha256=errada", "sha256=é"):
            self.assertEqual(self.aviso(valor, assinatura=assinatura).status_code, 403)
        self.assertFalse(Mensagem.objects.exists())
        self.client.force_login(self.ana)
        pagina = reverse("whatsapp:configurar", args=[self.organizacao.slug])
        self.assertContains(self.client.get(pagina), "assinatura que não confere")
        self.assertEqual(self.aviso(valor).status_code, 200)
        self.assertEqual(Mensagem.objects.count(), 1)
        with mock.patch("whatsapp.views.TAMANHO_DOS_AVISOS", 10):
            self.assertEqual(self.aviso(valor).status_code, 413)

    def test_modulo_desligado_outro_numero_e_outros_assuntos(self):
        self.conectar()
        valor = {"messages": [{"id": "wamid.x", "from": MARTA, "type": "text", "text": {"body": "Oi"}}]}
        self.aviso(valor, numero_id="1")
        self.aviso(valor, campo="account_update")
        self.organizacao.estado_dos_modulos["whatsapp"] = False
        self.organizacao.save()
        self.assertEqual(self.aviso(valor).status_code, 200)
        self.assertFalse(Mensagem.objects.exists())

    def test_o_que_nao_se_le_nao_segura_o_resto(self):
        self.conectar()
        boa = {"id": "wamid.boa", "from": MARTA, "type": "text", "text": {"body": "com\x00 zero"}}
        ruins = [{"id": "wamid.ruim", "from": MARTA, "type": "text"}, {"type": "text"}, "nada", {"id": "wamid.r", "from": MARTA, "type": "reaction"}]
        with self.assertLogs("cardume.whatsapp", "ERROR"):
            self.assertEqual(self.aviso({"messages": [*ruins, boa], "contacts": None}).status_code, 200)
        self.assertEqual([item.texto for item in Mensagem.objects.all()], ["com zero"])
        self.assertEqual(recebimento.ler_corpo(b"[1]"), {})
        self.assertEqual(recebimento.ler_corpo(b"{"), {})
        # with the database out, Meta is told to try again
        with mock.patch("whatsapp.recebimento._receber_mensagem", side_effect=OperationalError), self.assertRaises(OperationalError):
            self.aviso({"messages": [boa]})


class ReceberTestes(ComMeta):
    def setUp(self):
        super().setUp()
        self.conectar()

    def test_conversa_nova_vira_card(self):
        recebida = self.chega("Vocês fazem bolo?")
        card = Card.objects.get()
        self.assertEqual((card.titulo, card.descricao, card.lider), ("WhatsApp de Marta Lopes", "Vocês fazem bolo?", self.bia))
        self.assertEqual(card.vinculos.get().coluna, self.coluna)
        marta = Contato.objects.get()
        self.assertEqual((marta.nome, marta.telefone, list(marta.cards.all())), ("Marta Lopes", "+55 11 99888-7766", [card]))
        conversa = Conversa.objects.get()
        self.assertEqual((conversa.telefone, conversa.usuario_id, conversa.card), (MARTA, MARTA_ID, card))
        self.assertTrue(conversa.aberta and conversa.esperando_resposta)
        self.assertEqual((recebida.card, recebida.contato, recebida.direcao), (card, marta, "recebida"))
        if apps.is_installed("notificacoes"):
            from notificacoes.models import Notificacao

            self.assertEqual([aviso.tipo for aviso in Notificacao.objects.filter(destinatario=self.bia)].count("whatsapp.mensagem"), 1)

        # the same thing told twice, and a second message: the same card, one line in its timeline, no new notice
        self.chega("Vocês fazem bolo?")
        self.chega("É para sábado", wamid="wamid.2")
        self.assertEqual((Mensagem.objects.count(), Card.objects.count(), Contato.objects.count()), (2, 1, 1))
        self.assertEqual(Evento.objects.filter(card=card, dados__frase=recebimento.RECEBEU).count(), 1)
        if apps.is_installed("notificacoes"):
            self.assertEqual(Notificacao.objects.filter(destinatario=self.bia, tipo="whatsapp.mensagem").count(), 1)

    def test_o_idioma_e_o_da_instalacao(self):
        # Meta's request has no language of a person's
        with translation.override("en"):
            self.chega()
        self.assertEqual(Card.objects.get().titulo, "WhatsApp de Marta Lopes")

    def test_contato_que_a_equipe_ja_tinha(self):
        empresa = contatos.criar_contato(self.organizacao, {"nome": "Padaria", "tipo": "empresa", "telefone": "(11) 99888-7766"})
        marta = contatos.criar_contato(self.organizacao, {"nome": "Marta (padaria)", "telefone": "(11) 99888-7766"})
        outra, dono = organizacao_com_admin("outra", "dono@example.com")
        contatos.criar_contato(outra, {"nome": "De outra", "telefone": "11 99888-7766"})
        # WhatsApp writes this number without the ninth digit
        self.assertEqual(self.chega().contato, marta)
        self.assertEqual(Card.objects.get().titulo, "WhatsApp de Marta (padaria)")
        self.assertFalse(empresa.cards.exists())

    def test_quem_esconde_o_numero(self):
        recebida = self.chega(de="", nome="Marta")
        self.assertEqual((recebida.contato.nome, recebida.contato.telefone), ("Marta", ""))
        # when the number shows up, it is the same conversation
        self.assertEqual(self.chega("Oi", wamid="wamid.2").conversa, recebida.conversa)
        self.assertEqual(Conversa.objects.get().telefone, MARTA)
        # and someone else may have the number later
        nova = self.chega("Outra pessoa", wamid="wamid.3", de_id="BR.outra", nome="Rui")
        self.assertNotEqual(nova.conversa, recebida.conversa)
        self.assertEqual((nova.conversa.telefone, Conversa.objects.get(pk=recebida.conversa.pk).telefone), (MARTA, ""))
        self.assertEqual(self.chega(wamid="wamid.4", de="5511911112222", de_id="", nome="").contato.nome, "+55 11 91111-2222")

    def test_em_que_card_a_mensagem_entra(self):
        primeira = self.chega().card
        self.client.force_login(self.ana)
        # done a moment ago: "thank you" still belongs to it
        primeira.status = Card.Status.FINALIZADO
        primeira.save()
        self.assertEqual(self.chega("Obrigada!", wamid="wamid.2").card, primeira)
        # days later, it is another matter
        Conversa.objects.update(ultima_em=timezone.now() - timedelta(days=3))
        segunda = self.chega("Outro pedido", wamid="wamid.3").card
        self.assertNotEqual(segunda, primeira)
        # unless the person quotes a message of the first card
        citando = self.chega(wamid="wamid.4", type="text", text={"body": "Sobre este"}, context={"id": "wamid.1"})
        self.assertEqual((citando.card, citando.resposta_a.wamid), (primeira, "wamid.1"))
        self.assertContains(self.client.get(self.url(primeira)), "<blockquote")
        # a message of nobody's conversation is not found
        self.assertIsNone(self.chega(wamid="wamid.5", type="text", text={"body": "?"}, context={"id": "wamid.nada"}).resposta_a)

    def test_sem_coluna_a_conversa_espera(self):
        servicos.configurar(self.conta, coluna=None, lider=None, pais="55")
        self.chega("Bom dia")
        self.chega("Alguém aí?", wamid="wamid.2")
        self.assertFalse(Card.objects.exists())
        self.assertEqual(servicos.rodada(), 0)
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(reverse("whatsapp:configurar", args=[self.organizacao.slug])), "Há 1 conversa esperando")
        # the service inbox's column will do
        atendimento.configurar(atendimento.caixa_de(self.organizacao), self.coluna, self.ana, True)
        self.assertEqual(servicos.rodada(), 1)
        card = Card.objects.get()
        self.assertEqual((card.descricao, card.lider, card.mensagens_do_whatsapp.count()), ("Bom dia", self.ana, 2))
        self.assertEqual(self.chega("Oi", wamid="wamid.3").card, card)
        # an archived flow takes no new cards
        self.fluxo.arquivado = True
        self.fluxo.save()
        self.assertIsNone(servicos.destino(servicos.conta_de(self.organizacao))[0])

    def test_lider_que_saiu(self):
        self.bia.participacoes.all().delete()
        self.assertIsNone(self.chega().card.lider)

    def test_tipos_de_mensagem(self):
        casos = {
            "botao": ({"type": "button", "button": {"payload": "Combinado", "text": "Combinado"}}, "texto", "Combinado"),
            "lista": ({"type": "interactive", "interactive": {"type": "list_reply", "list_reply": {"id": "1", "title": "Bolo"}}}, "texto", "Bolo"),
            "lugar": (
                {"type": "location", "location": {"latitude": -23.5, "longitude": -46.6, "name": "Padaria"}},
                "localizacao",
                "Padaria\nhttps://www.openstreetmap.org/?mlat=-23.5&mlon=-46.6#map=17/-23.5/-46.6",
            ),
            "contatos": (
                {"type": "contacts", "contacts": [{"name": {"formatted_name": "Rui"}, "phones": [{"phone": "+55 11 1"}]}, {"name": {"formatted_name": "Lia"}}]},
                "contato",
                "Rui: +55 11 1\nLia",
            ),
            "novo": ({"type": "unsupported", "errors": [{"code": 131051}]}, "outro", ""),
            "vazio": ({"type": "interactive", "interactive": {"type": "nfm_reply"}}, "outro", ""),
        }
        for nome, (mensagem, tipo, texto) in casos.items():
            recebida = self.chega(wamid=f"wamid.{nome}", **mensagem)
            self.assertEqual((recebida.tipo, recebida.texto), (tipo, texto), nome)
        self.client.force_login(self.ana)
        pagina = self.client.get(self.url(Card.objects.get()))
        self.assertContains(pagina, 'href="https://www.openstreetmap.org/')
        self.assertContains(pagina, "só aparece no celular")

    def test_texto_de_fora_e_so_texto(self):
        recebida = self.chega("<script>alert(1)</script>", nome="<b>Marta</b>")
        self.client.force_login(self.ana)
        for url in (self.url(recebida.card), reverse("trabalho:card", args=[self.organizacao.slug, recebida.card.numero])):
            pagina = self.client.get(url)
            self.assertNotContains(pagina, "<script>alert(1)")
            self.assertNotContains(pagina, "<b>Marta</b>")

    def test_troca_de_numero(self):
        recebida = self.chega()
        sistema = {"type": "user_changed_number", "wa_id": "5511977776666", "user_id": "BR.novo", "previous_user_id": MARTA_ID, "body": "..."}
        self.aviso({"messages": [{"id": "wamid.s", "from": MARTA, "type": "system", "system": sistema}]})
        conversa = Conversa.objects.get()
        self.assertEqual((conversa.telefone, conversa.usuario_id), ("5511977776666", "BR.novo"))
        self.assertEqual(Contato.objects.get().telefone, "+55 11 97777-6666")
        self.assertEqual(self.chega(wamid="wamid.2", de="5511977776666", de_id="BR.novo").card, recebida.card)
        # of someone unknown, or of another kind: nothing
        self.aviso({"messages": [{"id": "wamid.t", "from": "5511900000000", "type": "system", "system": sistema}]})
        self.aviso({"messages": [{"id": "wamid.u", "from": MARTA, "type": "system", "system": {"type": "outro"}}]})
        self.assertEqual(Conversa.objects.count(), 1)

    def test_momento(self):
        futuro = self.chega(quando=timezone.now() + timedelta(days=2))
        self.assertLessEqual(futuro.enviada_em, timezone.now())
        # late news of an old message do not open the window again
        antiga = self.chega("Antiga", wamid="wamid.a", de="5511900000001", de_id="BR.antiga", quando=timezone.now() - timedelta(days=2))
        self.assertFalse(antiga.conversa.aberta)
        self.assertLessEqual(recebimento._momento("x"), timezone.now())


class EscreverTestes(ComMeta):
    def setUp(self):
        super().setUp()
        self.conectar()
        self.card = self.chega().card
        self.marta = Contato.objects.get()
        self.client.force_login(self.ana)

    def test_responder_dentro_das_24_horas(self):
        self.meta.wa_id = "5511998887766"  # Meta may write the number another way
        resposta = self.client.post(self.url(self.card), {"para": self.marta.pk, "texto": " Bom dia,\r\nMarta! "})
        enviada = Mensagem.objects.get(direcao="enviada")
        self.assertRedirects(resposta, f"{self.url(self.card)}?para={self.marta.pk}#mensagem-{enviada.pk}")
        self.assertEqual((enviada.texto, enviada.wamid, enviada.situacao, enviada.enviada_por), ("Bom dia,\nMarta!", "wamid.enviada1", "enviada", self.ana))
        metodo, caminho, _parametros, corpo, _autorizacao = self.meta.pedidos[-1]
        self.assertEqual((metodo, caminho), ("POST", f"/v27.0/{NUMERO}/messages"))
        self.assertEqual(
            corpo,
            {"messaging_product": "whatsapp", "recipient_type": "individual", "to": f"+{MARTA}", "type": "text", "text": {"body": "Bom dia,\nMarta!"}},
        )
        conversa = Conversa.objects.get()
        self.assertEqual((conversa.telefone, conversa.esperando_resposta), ("5511998887766", False))
        self.assertTrue(Evento.objects.filter(card=self.card, autor=self.ana, dados__frase=envio.ENVIOU).exists())
        self.assertContains(self.client.get(self.url(self.card)), "Bom dia,<br>Marta!")

    def test_o_que_aconteceu_com_ela(self):
        self.client.post(self.url(self.card), {"texto": "Oi"})
        enviada = Mensagem.objects.get(direcao="enviada")
        for situacao, esperada in (("delivered", "entregue"), ("sent", "entregue"), ("failed", "entregue"), ("read", "lida"), ("delivered", "lida"), ("nova", "lida")):
            self.status(situacao, recipient_user_id=MARTA_ID)
            enviada.refresh_from_db()
            self.assertEqual(enviada.situacao, esperada, situacao)
        # a reaction, and taking it back
        for emoji in ("👍", ""):
            self.chega(wamid=f"wamid.r{emoji}", type="reaction", reaction={"message_id": "wamid.enviada1", **({"emoji": emoji} if emoji else {})})
            enviada.refresh_from_db()
            self.assertEqual(enviada.reacao, emoji)
        self.assertEqual(Mensagem.objects.count(), 2)

    def test_falha_avisa_quem_mandou(self):
        self.client.force_login(self.bia)
        self.client.post(self.url(self.card), {"texto": "Oi"})
        self.status("failed", errors=[{"code": 131026, "title": "Undeliverable"}])
        enviada = Mensagem.objects.get(direcao="enviada")
        self.assertEqual((enviada.situacao, enviada.erro_codigo), ("falhou", 131026))
        self.assertContains(self.client.get(self.url(self.card)), "pode não ter WhatsApp")
        if apps.is_installed("notificacoes"):
            from notificacoes.models import Notificacao

            aviso = Notificacao.objects.get(tipo="whatsapp.falha")
            self.assertEqual((aviso.destinatario, aviso.dados["codigo"]), (self.bia, 131026))
        with translation.override("en"):
            self.assertEqual(servicos.valores_da_falha({"contato": "Marta", "codigo": 5, "detalhe": "Odd"})["motivo"], enviada_em_ingles("Odd", 5))

    def test_noticia_antes_da_resposta_da_meta(self):
        """Meta may tell about a message before the request that sent it is answered: it is asked to tell again."""
        enviando = Mensagem.objects.create(
            organizacao=self.organizacao, card=self.card, conversa=Conversa.objects.get(), direcao="enviada", texto="Oi", situacao="enviando"
        )
        self.assertEqual(self.status("delivered", wamid="wamid.nova").status_code, 503)
        # one of another system, with nothing going out here
        enviando.delete()
        self.assertEqual(self.status("delivered", wamid="wamid.nova").status_code, 200)

    def test_fora_das_24_horas_so_modelo(self):
        Conversa.objects.update(janela_ate=timezone.now() - timedelta(minutes=1))
        pagina = self.client.get(self.url(self.card))
        self.assertContains(pagina, "só aceita um modelo")
        self.assertNotContains(pagina, 'name="texto"')
        resposta = self.client.post(self.url(self.card), {"texto": "Olá de novo"})
        self.assertContains(resposta, "Agora só dá para mandar um modelo aprovado")
        self.assertContains(resposta, "Olá de novo", msg_prefix="what was typed is not lost")
        self.assertFalse(self.meta.pedidos)

        escolhido = self.client.get(self.url(self.card), {"modelo": "lembrete|pt_BR"})
        self.assertContains(escolhido, 'name="var_1"')
        dados = {"acao": "modelo", "modelo": "lembrete|pt_BR", "var_1": "Marta", "var_2": ""}
        self.assertContains(self.client.post(self.url(self.card), dados), "errorlist")
        self.client.post(self.url(self.card), {**dados, "var_2": "às\n 15h"})
        enviada = Mensagem.objects.get(direcao="enviada")
        self.assertEqual((enviada.tipo, enviada.texto), ("modelo", "Padaria\n\nOlá, Marta! Seu pedido fica pronto às 15h.\n\nEquipe da padaria"))
        self.assertEqual(
            self.meta.pedidos[-1][3]["template"],
            {
                "name": "lembrete",
                "language": {"code": "pt_BR"},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": "Marta"}, {"type": "text", "text": "às 15h"}]}],
            },
        )
        self.assertContains(self.client.post(self.url(self.card), {**dados, "modelo": "sumiu|pt_BR"}), "não está mais na lista")

    def test_modelo_para_quem_nunca_escreveu(self):
        card = Card.objects.create(organizacao=self.organizacao, numero=900, titulo="Rui", criado_por=self.ana)
        rui = contatos.criar_contato(self.organizacao, {"nome": "Rui", "telefone": "11 97777-6666"})
        sem_telefone = contatos.criar_contato(self.organizacao, {"nome": "Sem telefone"})
        self.assertContains(self.client.get(self.url(card)), "não tem contatos")
        contatos.vincular(card, sem_telefone, self.ana)
        self.assertContains(self.client.get(self.url(card)), "não tem um telefone completo")
        contatos.vincular(card, rui, self.ana)
        pagina = self.client.get(self.url(card))
        self.assertContains(pagina, "Para Rui, +55 11 97777-6666")
        self.assertContains(self.client.post(self.url(card), {"para": rui.pk, "texto": "Oi"}), "ainda não escreveu")
        modelo = {"acao": "modelo", "para": rui.pk, "modelo": "lembrete|pt_BR", "var_1": "Rui", "var_2": "amanhã"}
        self.client.post(self.url(card), modelo)
        self.assertEqual(self.meta.pedidos[-1][3]["to"], "+5511977776666")
        self.assertContains(self.client.post(self.url(card), {**modelo, "para": sem_telefone.pk}), "não tem um telefone completo")
        # the answer comes to the card it was sent from
        self.assertEqual(self.chega("Combinado!", wamid="wamid.r", de="551177776666", de_id="BR.rui", nome="Rui").card, card)

    def test_escrever_de_outro_card_traz_a_conversa(self):
        outro = Card.objects.create(organizacao=self.organizacao, numero=901, titulo="Bolo", criado_por=self.ana)
        contatos.vincular(outro, self.marta, self.ana)
        self.assertContains(self.client.get(self.url(outro)), f"A conversa está agora no card #{self.card.numero}")
        self.client.post(self.url(outro), {"texto": "Sobre o bolo"})
        self.assertEqual(self.chega("Sim?", wamid="wamid.2").card, outro)
        # someone who cannot see the other card is not told which one it is
        outro.secreto = True
        outro.save()
        self.client.force_login(self.bia)
        pagina = self.client.get(self.url(self.card))
        self.assertContains(pagina, "em outro card")
        self.assertNotContains(pagina, "Bolo")

    def test_quem_so_tem_o_id(self):
        Contato.objects.update(telefone="")
        Conversa.objects.update(telefone="")
        self.client.post(self.url(self.card), {"texto": "Oi"})
        corpo = self.meta.pedidos[-1][3]
        self.assertEqual((corpo["recipient"], "to" in corpo), (MARTA_ID, False))
        self.assertContains(self.client.get(self.url(self.card)), "que não mostra o número")

    def test_a_meta_recusa(self):
        self.meta.erro = (400, 131047, "Re-engagement message")
        resposta = self.client.post(self.url(self.card), {"texto": "Olá"})
        self.assertContains(resposta, "Agora só dá para mandar um modelo aprovado")
        self.assertFalse(Mensagem.objects.filter(direcao="enviada").exists())
        self.assertFalse(Conversa.objects.get().aberta)
        # a refused token is shown to the admins, until one works
        Conversa.objects.update(janela_ate=timezone.now() + timedelta(hours=1))
        self.meta.erro = (401, 190, "Expired")
        self.client.post(self.url(self.card), {"texto": "Olá"})
        configurar = reverse("whatsapp:configurar", args=[self.organizacao.slug])
        self.assertContains(self.client.get(configurar), "A Meta recusou o token de acesso")
        self.meta.erro = None
        self.client.post(self.url(self.card), {"texto": "Olá"})
        self.assertNotContains(self.client.get(configurar), "A Meta recusou o token de acesso")

    def test_sem_resposta_ninguem_sabe_se_saiu(self):
        self.meta.erro = TimeoutError()
        resposta = self.client.post(self.url(self.card), {"texto": "Olá"}, follow=True)
        self.assertContains(resposta, "pode ter saído ou não")
        self.assertEqual(Mensagem.objects.get(direcao="enviada").situacao, "falhou")
        self.meta.erro = None
        with mock.patch.object(self.meta, "responder", return_value=b'{"messages": []}'):
            self.client.post(self.url(self.card), {"texto": "Olá"})
        self.assertEqual(Mensagem.objects.filter(situacao="falhou").count(), 2)
        # and one the server left halfway
        parada = Mensagem.objects.create(organizacao=self.organizacao, card=self.card, direcao="enviada", texto="Oi", situacao="enviando")
        self.assertEqual(envio.encerrar_as_paradas(), 0)
        Mensagem.objects.filter(pk=parada.pk).update(enviada_em=timezone.now() - timedelta(minutes=10))
        self.assertEqual(envio.encerrar_as_paradas(), 1)

    def test_limites(self):
        conversa = Conversa.objects.get()
        with self.assertRaisesMessage(ValidationError, "Escreva a mensagem"):
            envio.enviar_texto(self.conta, conversa, self.card, "  ", self.ana)
        with self.assertRaisesMessage(ValidationError, "4096"):
            envio.enviar_texto(self.conta, conversa, self.card, "a" * 4097, self.ana)
        with mock.patch.object(envio, "LIMITE_POR_HORA", 0), self.assertRaisesMessage(ValidationError, "muitas mensagens"):
            envio.enviar_texto(self.conta, conversa, self.card, "Oi", self.ana)
        outra, dono = organizacao_com_admin("outra", "dono@example.com")
        alheio = Card.objects.create(organizacao=outra, numero=1, titulo="Deles", criado_por=dono)
        with self.assertRaises(ValueError):
            envio.enviar_texto(self.conta, conversa, alheio, "Oi", self.ana)

    def test_quem_ve_e_quem_escreve(self):
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(self.url(self.card)).status_code, 200)
        with mock.patch("organizacoes.models.Membro.pode", lambda membro, codigo: codigo != "whatsapp.enviar"):
            self.assertNotContains(self.client.get(self.url(self.card)), "titulo-escrever")
            self.assertEqual(self.client.post(self.url(self.card), {"texto": "Oi"}).status_code, 403)
        with mock.patch("organizacoes.models.Membro.pode", lambda membro, codigo: codigo != "whatsapp.ver"):
            self.assertEqual(self.client.get(self.url(self.card)).status_code, 403)
        self.card.secreto, self.card.lider = True, None
        self.card.save()
        self.assertEqual(self.client.get(self.url(self.card)).status_code, 404)

    def test_a_lista_se_atualiza_sozinha(self):
        htmx = {"HX-Request": "true"}
        versao = self.client.get(self.url(self.card)).context["versao"]
        self.assertEqual(self.client.get(self.url(self.card), {"versao": versao}, headers=htmx).status_code, 204)
        self.chega("Mais uma", wamid="wamid.2")
        nova = self.client.get(self.url(self.card), {"versao": versao, "fechada": "1"}, headers=htmx)
        self.assertContains(nova, "Mais uma")
        self.assertContains(nova, "Atualizar a página")
        self.assertNotContains(nova, "<html")

    def test_paineis(self):
        for url in (
            reverse("trabalho:card", args=[self.organizacao.slug, self.card.numero]),
            reverse("contatos:contato", args=[self.organizacao.slug, self.marta.pk]),
            reverse("atendimento:caixa", args=[self.organizacao.slug]),
        ):
            self.assertContains(self.client.get(url), self.url(self.card), msg_prefix=url)
        self.assertContains(self.client.get(reverse("atendimento:caixa", args=[self.organizacao.slug])), "esperando resposta")
        self.assertContains(
            self.client.get(reverse("configuracoes", args=[self.organizacao.slug])),
            reverse("whatsapp:configurar", args=[self.organizacao.slug]),
        )
        # a card with someone to write to, and one without
        outro = Card.objects.create(organizacao=self.organizacao, numero=902, titulo="Bolo", criado_por=self.ana)
        pagina = reverse("trabalho:card", args=[self.organizacao.slug, outro.numero])
        self.assertNotContains(self.client.get(pagina), "titulo-whatsapp-do-card")
        contatos.vincular(outro, self.marta, self.ana)
        self.assertContains(self.client.get(pagina), "Escrever no WhatsApp aos contatos")
        self.conta.delete()
        self.assertContains(self.client.get(reverse("atendimento:caixa", args=[self.organizacao.slug])), "Conectar o número da empresa")

    def test_dados_pessoais(self):
        self.client.post(self.url(self.card), {"texto": "Oi, Marta"})
        dados = contatos.exportar_contato(self.marta, por=self.ana)
        self.assertEqual(dados["whatsapp"]["conversas"], [{"numero": MARTA, "usuario_do_whatsapp": MARTA_ID}])
        self.assertEqual([item["mensagem"] for item in dados["whatsapp"]["mensagens"]], ["Bom dia!", "Oi, Marta"])
        self.assertNotIn("whatsapp", contatos.exportar_contato(contatos.criar_contato(self.organizacao, {"nome": "Rui"})))
        self.assertEqual([item["mensagem"] for item in servicos.dados_pessoais(self.ana, [self.organizacao.pk])], ["Oi, Marta"])
        # forgotten, the person leaves no number behind; the messages stay on the card, like comments
        contatos.apagar_contato(self.marta)
        self.assertFalse(Conversa.objects.exists())
        self.assertContains(self.client.get(self.url(self.card)), "Um contato apagado")


def enviada_em_ingles(detalhe, codigo):
    from whatsapp.erros import explicar

    return explicar(codigo, detalhe)


class ArquivosTestes(ComMeta):
    def setUp(self):
        super().setUp()
        self.conectar()
        self.client.force_login(self.ana)

    def foto(self, **resto):
        self.meta.arquivos["777"] = (b"\xff\xd8foto", "image/jpeg")
        return self.chega(wamid="wamid.f", type="image", image={"id": "777", "caption": "Assim", "mime_type": "image/jpeg"}, **resto)

    def test_vai_para_os_arquivos_do_card(self):
        recebida = self.foto()
        self.assertEqual((recebida.tipo, recebida.texto, recebida.midia_situacao), ("imagem", "Assim", "pendente"))
        self.assertContains(self.client.get(self.url(recebida.card)), "chega em instantes")
        self.assertEqual(servicos.rodada(), 1)
        recebida.refresh_from_db()
        arquivo = Arquivo.objects.get()
        self.assertEqual((recebida.arquivo, recebida.midia_situacao, arquivo.card), (arquivo, "salva", recebida.card))
        self.assertEqual(bytes(arquivo.conteudo.dados), b"\xff\xd8foto")
        self.assertRegex(arquivo.nome, r"^whatsapp-\d{4}-\d\d-\d\d-\d{6}\.jpg$")
        self.assertContains(self.client.get(self.url(recebida.card)), arquivo.nome)
        self.assertEqual(servicos.rodada(), 0)
        arquivo.delete()
        self.assertContains(self.client.get(self.url(recebida.card)), "o arquivo foi apagado")

    def test_documento_guarda_o_nome(self):
        self.meta.arquivos["8"] = (b"%PDF", "application/pdf")
        self.chega(type="document", document={"id": "8", "filename": "pedido.pdf"})
        servicos.rodada()
        self.assertEqual(Arquivo.objects.get().nome, "pedido.pdf")

    def test_grande_demais(self):
        recebida = self.foto()
        with mock.patch.object(midias.arquivos, "MB", 0):
            servicos.rodada()
        recebida.refresh_from_db()
        self.assertEqual(recebida.midia_situacao, "falhou")
        self.assertIn("passa do tamanho máximo", recebida.midia_erro)
        # Meta's word about the size is not enough
        with mock.patch.object(grafo, "pedir", return_value={"url": "https://lookaside.example/777"}), self.assertRaises(grafo.GrandeDemais):
            grafo.baixar(self.conta, "777", 3)

    def test_tenta_de_novo_ate_os_sete_dias(self):
        recebida = self.foto()
        with mock.patch.object(midias.arquivos, "cota", return_value=0):
            self.assertEqual(servicos.rodada(), 0)
        recebida.refresh_from_db()
        self.assertEqual((recebida.midia_situacao, recebida.midia_tentativas), ("pendente", 1))
        self.assertContains(self.client.get(self.url(recebida.card)), "Não há espaço")
        self.meta.erro = (500, 131000, "Something went wrong")
        Mensagem.objects.update(midia_tentar_em=timezone.now(), enviada_em=timezone.now() - timedelta(days=6, hours=23, minutes=58))
        servicos.rodada()
        recebida.refresh_from_db()
        self.assertEqual(recebida.midia_situacao, "falhou")
        self.assertIn("sete dias", recebida.midia_erro)


class ProntosTestes(ComMeta):
    def test_os_que_dao_para_mandar(self):
        corpo = {"type": "BODY", "text": "Olá, {{nome}}!"}
        self.assertEqual(prontos.ler_modelo(LEMBRETE)["variaveis"], ["1", "2"])
        nomeado = prontos.ler_modelo({**LEMBRETE, "parameter_format": "NAMED", "components": [corpo]})
        self.assertEqual(
            prontos.preencher(nomeado, {"nome": "Ana  Lia"}),
            ("Olá, Ana Lia!", [{"type": "body", "parameters": [{"type": "text", "parameter_name": "nome", "text": "Ana Lia"}]}]),
        )
        self.assertEqual(prontos.preencher(prontos.ler_modelo({**LEMBRETE, "components": [{"type": "BODY", "text": "Olá!"}]}), {}), ("Olá!", []))
        self.assertEqual(prontos.variaveis("{{10}} {{2}} {{2}}"), ["2", "10"])
        for recusado in (
            {"status": "PAUSED"},
            {"category": "AUTHENTICATION"},
            {"components": []},
            {"components": [{"type": "HEADER", "format": "IMAGE"}, corpo]},
            {"components": [{"type": "HEADER", "format": "TEXT", "text": "{{1}}"}, corpo]},
            {"components": [corpo, {"type": "BUTTONS", "buttons": [{"type": "URL", "url": "https://x.example/{{1}}"}]}]},
            {"components": [corpo, {"type": "BUTTONS", "buttons": [{"type": "COPY_CODE"}]}]},
        ):
            self.assertIsNone(prontos.ler_modelo({**LEMBRETE, **recusado}), recusado)
        with self.assertRaisesMessage(ValidationError, "longo demais"):
            prontos.preencher(nomeado, {"nome": "a" * 501})

    def test_varias_paginas_e_os_que_ficam_de_fora(self):
        self.conectar()
        paginas = [
            {"data": [LEMBRETE, {"status": "APPROVED"}, None], "paging": {"cursors": {"after": "abc"}, "next": "https://..."}},
            {"data": [{**LEMBRETE, "name": "agradecimento"}]},
        ]
        with mock.patch.object(grafo, "pedir", side_effect=paginas) as pedir:
            prontos.atualizar(self.conta)
        self.assertEqual([modelo["nome"] for modelo in self.conta.modelos], ["agradecimento", "lembrete"])
        self.assertEqual((self.conta.modelos_fora, pedir.call_args.kwargs["after"]), (1, "abc"))

    def test_o_trabalhador_traz_a_lista_de_vez_em_quando(self):
        self.conectar()
        servicos.rodada()
        self.assertFalse(self.meta.pedidos)
        Conta.objects.update(modelos_em=timezone.now() - timedelta(days=1))
        self.meta.modelos = []
        servicos.rodada()
        self.assertEqual(Conta.objects.get().modelos, [])
        Conta.objects.update(modelos_em=None)
        self.meta.erro = (400, 190, "Expired")
        with self.assertLogs("cardume.whatsapp", "WARNING"):
            servicos.rodada()
        self.meta.pedidos.clear()
        servicos.rodada()
        self.assertFalse(self.meta.pedidos, "a refused account is not asked every round")


class TelefonesTestes(TestCase):
    def test_como_as_pessoas_escrevem(self):
        for escrito, esperado in {
            "(11) 99888-7766": "5511998887766",
            "011 99888-7766": "5511998887766",
            "+55 11 99888-7766": "5511998887766",
            "55 11 99888-7766": "5511998887766",
            "0055 11 99888-7766": "5511998887766",
            "+1 (650) 555-1234": "16505551234",
            "(55) 99888-7766": "5555998887766",  # an area code that is also the country's
            "99888-7766": "",
            "ramal 12": "",
            "": "",
        }.items():
            self.assertEqual(telefones.completo(escrito, "55"), esperado, escrito)

    def test_as_grafias_do_whatsapp(self):
        self.assertEqual(telefones.grafias("5511998887766"), telefones.grafias("551198887766"))
        self.assertEqual(telefones.grafias("5215512345678"), telefones.grafias("525512345678"))
        self.assertEqual(telefones.grafias("551133334444"), {"551133334444"}, "a landline has no ninth digit")
        self.assertEqual(telefones.grafias("16505551234"), {"16505551234"})
        self.assertEqual(telefones.grafias(""), set())
        self.assertEqual(telefones.legivel("16505551234"), "+16505551234")
        self.assertEqual(telefones.legivel("551133334444"), "+55 11 3333-4444")


class ChamadasTestes(TestCase):
    def test_so_a_rede_publica(self):
        conta = Conta(numero_id=NUMERO, conta_id=WABA, token="t", segredo="s")
        with override_settings(WHATSAPP_API="http://127.0.0.1:9/v27.0", WHATSAPP_REDE_INTERNA=False), self.assertRaises(grafo.Recusa):
            grafo.pedir(conta, "GET", NUMERO)
        with override_settings(WHATSAPP_API="https://127.0.0.1:9/v27.0", WHATSAPP_REDE_INTERNA=False), self.assertRaisesMessage(grafo.Recusa, "rede interna"):
            grafo.pedir(conta, "GET", NUMERO)

    def test_respostas_estranhas(self):
        conta = Conta(numero_id=NUMERO, conta_id=WABA, token="t", segredo="s")
        with mock.patch.object(grafo.saida, "verificar"), mock.patch.object(grafo, "_abridor") as abridor:
            abridor.open.return_value = Resposta(b"[]")
            with self.assertRaises(grafo.Recusa) as recusa:
                grafo.pedir(conta, "GET", NUMERO)
            self.assertTrue(recusa.exception.incerta)
            abridor.open.side_effect = urllib.error.HTTPError("https://x", 502, "erro", {}, io.BytesIO(b"<html>"))
            with self.assertRaisesMessage(grafo.Recusa, "erro 502"):
                grafo.pedir(conta, "GET", NUMERO)
        with mock.patch.object(grafo, "pedir", return_value={"file_size": "?", "url": ""}), self.assertRaises(grafo.Recusa):
            grafo.baixar(conta, "1", 100)
