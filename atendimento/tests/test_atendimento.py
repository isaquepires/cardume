"""The service inbox: where an email goes, what it becomes, what is left out, reading the mailbox and the inbox page."""

from unittest import mock

from django.apps import apps
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from atendimento import servicos
from atendimento.models import Caixa
from contatos import servicos as contatos
from contatos.models import Contato, Mensagem
from modulos.registro import ligado
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho.models import Card, Evento
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin

CAIXA = {
    "CAIXA_ENDERECO": "atendimento@cardume.example",
    "CAIXA_IMAP_SERVIDOR": "imap.cardume.example",
    "CAIXA_IMAP_USUARIO": "atendimento@cardume.example",
    "CAIXA_IMAP_SENHA": "senha-de-teste",
    "DEFAULT_FROM_EMAIL": "Cardume <nao-responda@cardume.example>",
}


def email(para, assunto="Pedido de orçamento", de="Marta Lopes <marta@padaria.example>", corpo="Olá!", **cabecalhos):
    linhas = [f"From: {de}", f"To: {para}", f"Subject: {assunto}", "Message-ID: " + cabecalhos.pop("message_id", "<1@padaria.example>")]
    linhas += [f"{nome.replace('_', '-')}: {valor}" for nome, valor in cabecalhos.items()]
    tipo = "text/html" if corpo.startswith("<") else "text/plain"
    linhas += [f"Content-Type: {tipo}; charset=utf-8", "", corpo]
    return "\r\n".join(linhas).encode()


@override_settings(**CAIXA)
class CaixaTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        self.fluxo = fluxo(self.organizacao, self.ana, nome="Atendimento", colunas=("Novos", "Em atendimento"))
        self.coluna = self.fluxo.colunas.order_by("ordem").first()
        self.caixa = servicos.caixa_de(self.organizacao)
        servicos.configurar(self.caixa, self.coluna, self.bia, True, por=self.ana)
        self.endereco = servicos.endereco(self.caixa)

    def test_conversa_nova_e_resposta(self):
        self.assertRegex(self.endereco, r"^atendimento\+[a-f0-9]{10}@cardume\.example$")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(servicos.receber(email(self.endereco, corpo="Olá!\r\nQuanto custa um site?")), "novo")
        card = Card.objects.get()
        self.assertEqual((card.titulo, card.lider, card.criado_por), ("Pedido de orçamento", self.bia, None))
        self.assertEqual(card.descricao, "Olá!\nQuanto custa um site?")
        self.assertEqual(card.vinculos.get().coluna, self.coluna)
        marta = Contato.objects.get()
        self.assertEqual((marta.nome, marta.email, list(marta.cards.all())), ("Marta Lopes", "marta@padaria.example", [card]))
        recebida = Mensagem.objects.get()
        self.assertEqual((recebida.direcao, recebida.corpo), ("recebida", "Olá!\nQuanto custa um site?"))
        self.assertTrue(Evento.objects.filter(card=card, tipo=Evento.Tipo.MODULO, dados__valores__assunto="Pedido de orçamento").exists())
        if apps.is_installed("notificacoes"):
            from notificacoes.models import Notificacao

            self.assertTrue(Notificacao.objects.filter(destinatario=self.bia, tipo="atendimento.email").exists())

        # the team answers from the card: replies come back to the inbox
        self.client.force_login(self.ana)
        url = reverse("contatos:emails", args=[self.organizacao.slug, card.numero])
        self.assertContains(self.client.get(url), self.endereco)
        self.client.post(url, {"para": [marta.pk], "assunto": "Re: Pedido de orçamento", "corpo": "Custa pouco."})
        enviada = Mensagem.objects.get(direcao="enviada")
        self.assertEqual(mail.outbox[-1].reply_to, [self.endereco])

        citada = "Combinado!\r\n\r\nEm seg., 14 de dez. de 2026, Ana Souza <\r\nana@example.com> escreveu:\r\n> Custa pouco."
        resposta = email(
            f"Agência <{self.endereco}>", "Re: Re: Pedido de orçamento", corpo=citada, message_id="<2@padaria.example>",
            In_Reply_To=enviada.message_id, References=f"<1@padaria.example> {enviada.message_id}",
        )
        self.assertEqual(servicos.receber(resposta), "resposta")
        self.assertEqual(card.mensagens.last().corpo, "Combinado!", "the quoted message is left out")
        self.assertEqual(servicos.receber(resposta), "repetido")
        self.assertEqual(Card.objects.count(), 1)
        self.assertEqual(Contato.objects.count(), 1, "the sender is found by their email")
        self.assertEqual(card.mensagens.count(), 3)

    def test_o_que_fica_de_fora(self):
        self.assertEqual(servicos.receber(email("outra@cardume.example")), "sem_caixa")
        self.assertEqual(servicos.receber(email("atendimento+naoexiste@cardume.example")), "sem_caixa")
        self.assertEqual(servicos.receber(email(self.endereco, Auto_Submitted="auto-replied")), "automatico")
        self.assertEqual(servicos.receber(email(self.endereco, de="MAILER-DAEMON@padaria.example")), "automatico")
        self.assertEqual(servicos.receber(email(self.endereco, Precedence="bulk")), "automatico")
        self.assertEqual(servicos.receber(email(self.endereco, de="sem endereço")), "sem_remetente")
        servicos.configurar(self.caixa, None, None, True)
        self.assertEqual(servicos.receber(email(self.endereco)), "sem_coluna")
        servicos.configurar(self.caixa, self.coluna, None, False)
        self.assertEqual(servicos.receber(email(self.endereco)), "sem_caixa")
        servicos.configurar(self.caixa, self.coluna, None, True)
        with mock.patch.object(servicos, "LIMITE_POR_HORA", 0):
            self.assertEqual(servicos.receber(email(self.endereco)), "limite")
        organizacoes.escolher_modulos(self.organizacao, [], por=self.ana)
        self.assertEqual(servicos.receber(email(self.endereco)), "desligado")
        self.assertFalse(Card.objects.exists())

    def test_html_encaminhado_e_sem_assunto(self):
        corpo = "<p>Bom dia,</p><div>o site&nbsp;caiu <b>de novo</b>.</div>"
        self.assertEqual(
            servicos.receber(email("suporte@padaria.example", assunto="", corpo=corpo, Delivered_To=self.endereco)), "novo"
        )
        card = Card.objects.get()
        self.assertEqual(card.titulo, "(sem assunto)")
        self.assertEqual(Mensagem.objects.get().corpo, "Bom dia,\no site\xa0caiu de novo.")

    def test_lider_que_saiu(self):
        Membro.objects.filter(usuario=self.bia).delete()
        self.assertEqual(servicos.receber(email(self.endereco)), "novo")
        self.assertIsNone(Card.objects.get().lider)

    @mock.patch.object(servicos, "INTERVALO", 0)
    def test_ler_a_caixa_por_imap(self):
        brutos = {b"1": email(self.endereco), b"2": email(self.endereco, Auto_Submitted="auto-replied"), b"3": b"\xff"}
        imap = mock.MagicMock()
        imap.__enter__.return_value = imap

        def uid(comando, *args):
            if comando == "search":
                return "OK", [b"1 2 3"]
            if comando == "fetch":
                return "OK", [(b"1 (BODY[] {10}", brutos[args[0]]), b")"]
            return "OK", [b""]

        imap.uid.side_effect = uid
        with mock.patch("atendimento.servicos.imaplib.IMAP4_SSL", return_value=imap) as conexao, mock.patch.object(
            servicos, "receber", side_effect=["novo", "automatico", RuntimeError("quebrado")]
        ), self.assertLogs("cardume.atendimento", "ERROR"):
            self.assertEqual(servicos.buscar_emails(), 1)
        conexao.assert_called_once_with("imap.cardume.example", 993, timeout=30)
        imap.login.assert_called_once_with("atendimento@cardume.example", "senha-de-teste")
        guardados = [chamada.args[1] for chamada in imap.uid.call_args_list if chamada.args[0] == "store"]
        self.assertEqual(guardados, [b"1", b"2", b"3"])

        imap.uid.reset_mock()
        with mock.patch("atendimento.servicos.imaplib.IMAP4_SSL", return_value=imap), mock.patch.object(
            servicos, "receber", side_effect=["sem_coluna", "limite", "novo"]
        ):
            servicos.buscar_emails()
        guardados = [chamada.args[1] for chamada in imap.uid.call_args_list if chamada.args[0] == "store"]
        self.assertEqual(guardados, [b"3"], "what must wait stays unread")

        with override_settings(CAIXA_IMAP_SERVIDOR=""), mock.patch("atendimento.servicos.imaplib.IMAP4_SSL") as conexao:
            self.assertEqual(servicos.buscar_emails(), 0)
        conexao.assert_not_called()
        self.addCleanup(setattr, servicos, "_proxima_leitura", 0.0)
        with mock.patch.object(servicos, "INTERVALO", 3600), mock.patch(
            "atendimento.servicos.imaplib.IMAP4_SSL", return_value=imap
        ) as conexao, mock.patch.object(servicos, "receber", return_value="automatico"):
            servicos.buscar_emails()
            servicos.buscar_emails()
        self.assertEqual(conexao.call_count, 1, "the mailbox is read again only after INTERVALO")

    def test_pagina_e_configuracao(self):
        url = reverse("atendimento:caixa", args=[self.organizacao.slug])
        self.client.force_login(self.ana)
        servicos.receber(email(self.endereco))
        pagina = self.client.get(url)
        self.assertContains(pagina, self.endereco)
        self.assertContains(pagina, "Pedido de orçamento")
        segunda = self.fluxo.colunas.order_by("ordem").last()
        resposta = self.client.post(url, {"coluna": segunda.pk, "lider": "", "ativa": "on"}, follow=True)
        self.assertContains(resposta, "Caixa de atendimento salva.")
        self.caixa.refresh_from_db()
        self.assertEqual((self.caixa.coluna, self.caixa.lider), (segunda, None))
        self.assertIn("caixa_configurada", [linha.acao for linha in self.organizacao.auditoria.all()])

        self.client.force_login(self.bia)
        pagina = self.client.get(url)
        self.assertContains(pagina, "Conversas novas viram cards em Atendimento, na coluna Em atendimento.")
        self.assertEqual(self.client.post(url, {"ativa": "on"}).status_code, 403)
        with override_settings(CAIXA_ENDERECO=""):
            self.assertContains(self.client.get(url), "ainda não tem uma caixa de e-mail")
            self.assertEqual(contatos.endereco_de_resposta(Card.objects.get(), self.bia), "bia@example.com")

    def test_precisa_dos_contatos(self):
        organizacoes.escolher_modulos(self.organizacao, ["atendimento"], por=self.ana)
        self.assertTrue(ligado(self.organizacao, "contatos"), "choosing the inbox turns contacts on")
        estado = dict(self.organizacao.estado_dos_modulos, contatos=False)
        self.organizacao.estado_dos_modulos = estado
        self.organizacao.save()
        self.assertFalse(ligado(self.organizacao, "atendimento"), "without contacts, the inbox is off")
        self.client.force_login(self.ana)
        pagina = self.client.get(reverse("configuracoes", args=[self.organizacao.slug]))
        self.assertContains(pagina, "Liga junto: Contatos.")

    def test_modelo_de_fluxo_leva_a_caixa(self):
        if not apps.is_installed("modelos"):
            self.skipTest("needs the flow templates module")
        from modelos import servicos as modelos

        self.assertEqual(servicos.exportar_fluxo(self.fluxo), {"coluna": 0})
        outra, admin = organizacao_com_admin("Outra", "outra@example.com")
        novo, deixados = modelos.criar_fluxo(outra, "Suporte", ["Entrada"], "", admin, modulos={"atendimento": {"coluna": 0}})
        self.assertEqual(deixados, [])
        self.assertEqual(Caixa.objects.get(organizacao=outra).coluna, novo.colunas.get())
        self.assertIsNone(servicos.exportar_fluxo(fluxo(outra, admin, nome="Sem caixa")))
