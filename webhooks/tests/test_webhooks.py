"""Webhooks: where they may point, which events become deliveries and with what, signing and sending them with new
attempts, and the pages."""

import hashlib
import hmac
import json
import socket
import urllib.error
from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from organizacoes.models import RegistroDeAuditoria
from trabalho import servicos as trabalho
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin
from webhooks import destino, entrega, eventos, servicos
from webhooks.models import Entrega, Evento, Webhook

ENDERECO = "https://sistema.example.com/ganchos"


class Resposta:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def falha_http(status):
    return urllib.error.HTTPError(ENDERECO, status, "erro", hdrs={}, fp=None)


@override_settings(WEBHOOKS_REDE_INTERNA=True)
class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.organizacao.estado_dos_modulos = {"api": True, "webhooks": True}
        self.organizacao.save()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana, colunas=("Entrada", "Fazendo", "Feito"))
        self.entrada, self.fazendo, self.feito = self.quadro.colunas.order_by("ordem")
        self.webhook = Webhook.objects.create(
            organizacao=self.organizacao, nome="ERP", url=ENDERECO, eventos=list(Evento.values), criado_por=self.ana
        )

    def card(self, titulo="Proposta", coluna=None):
        with self.captureOnCommitCallbacks(execute=True):
            return trabalho.criar_card(self.organizacao, titulo, self.ana, coluna=coluna or self.entrada)

    def eventos(self, webhook=None):
        return list((webhook or self.webhook).entregas.order_by("pk").values_list("evento", flat=True))


class DestinoTestes(TestCase):
    def resolver(self, *ips):
        return mock.patch(
            "webhooks.destino.socket.getaddrinfo", return_value=[(None, None, None, "", (ip, 443)) for ip in ips]
        )

    def test_publico(self):
        with self.resolver("93.184.216.34"):
            destino.verificar(ENDERECO)

    def test_recusados(self):
        for url, ips in (
            ("http://sistema.example.com/", ["93.184.216.34"]),
            ("ftp://sistema.example.com/", ["93.184.216.34"]),
            (ENDERECO, ["10.0.0.5"]),
            (ENDERECO, ["93.184.216.34", "127.0.0.1"]),
            (ENDERECO, ["169.254.169.254"]),
            (ENDERECO, ["::1"]),
            (ENDERECO, ["fe80::1%eth0"]),
            ("https:///sem-host", ["93.184.216.34"]),
        ):
            with self.subTest(url=url, ips=ips), self.resolver(*ips), self.assertRaises(destino.DestinoRecusado):
                destino.verificar(url)
        with mock.patch("webhooks.destino.socket.getaddrinfo", side_effect=socket.gaierror), self.assertRaises(
            destino.DestinoRecusado
        ):
            destino.verificar(ENDERECO)

    def test_conecta_ao_endereco_conferido(self):
        with self.resolver("93.184.216.34"), mock.patch("webhooks.destino.socket.create_connection") as criar:
            destino.conectar(("sistema.example.com", 443), 10)
        criar.assert_called_once_with(("93.184.216.34", 443), 10, None)
        # the name now answers with an internal address: no connection
        with self.resolver("10.0.0.5"), mock.patch("webhooks.destino.socket.create_connection") as criar, self.assertRaises(
            destino.DestinoRecusado
        ):
            destino.conectar(("sistema.example.com", 443), 10)
        criar.assert_not_called()
        with mock.patch("webhooks.destino.socket.getaddrinfo", return_value=[]), self.assertRaises(destino.DestinoRecusado):
            destino.conectar(("sistema.example.com", 443), 10)

    def test_entregas_usam_a_conexao_conferida(self):
        self.assertTrue(any(isinstance(item, entrega._Https) for item in entrega._abridor.handlers))
        self.assertIs(entrega._Conexao("sistema.example.com")._create_connection, destino.conectar)
        with self.resolver("10.0.0.5"), self.assertRaises(destino.DestinoRecusado):
            entrega._abridor.open(ENDERECO, data=b"{}", timeout=1)

    @override_settings(WEBHOOKS_REDE_INTERNA=True)
    def test_rede_interna(self):
        with mock.patch("webhooks.destino.socket.create_connection") as criar:
            destino.conectar(("localhost", 9000), 5)
        criar.assert_called_once_with(("localhost", 9000), 5, None)
        destino.verificar("http://localhost:9000/ganchos")
        with self.assertRaises(destino.DestinoRecusado):
            destino.verificar("ftp://localhost/")


class EventosTestes(Base):
    def test_card(self):
        card = self.card()
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.editar_card(card, self.bia, prazo=timezone.localdate())
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.mover_card(card.vinculos.get(), self.fazendo, self.bia)
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.alterar_status(card, "finalizado", self.bia)
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.comentar(card, self.bia, "Aprovado")
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.desvincular_card(card.vinculos.get(), self.bia)
        self.assertEqual(
            self.eventos(),
            ["card.criado", "card.movido", "card.editado", "card.movido", "card.status", "card.comentado", "card.saiu_do_fluxo"],
        )
        movido = self.webhook.entregas.filter(evento="card.movido").order_by("pk").last().corpo
        self.assertEqual(movido["dados"]["de_coluna"], {"id": self.entrada.pk, "nome": "Entrada"})
        self.assertEqual(movido["dados"]["para_coluna"], {"id": self.fazendo.pk, "nome": "Fazendo"})
        self.assertEqual(movido["autor"], {"id": self.bia.pk, "nome": "Bia Lima"})
        self.assertEqual(movido["organizacao"]["slug"], self.slug)
        self.assertEqual(movido["dados"]["card"]["numero"], card.numero)
        self.assertTrue(movido["dados"]["card"]["url"].startswith("http"))
        editado = self.webhook.entregas.get(evento="card.editado").corpo
        self.assertEqual(editado["dados"]["campos"], ["prazo"])
        status = self.webhook.entregas.get(evento="card.status").corpo
        self.assertEqual((status["dados"]["de"], status["dados"]["para"]), ("ativo", "finalizado"))
        self.assertEqual(self.webhook.entregas.get(evento="card.comentado").corpo["dados"]["comentario"]["texto"], "Aprovado")

    def test_tarefas(self):
        card = self.card()
        with self.captureOnCommitCallbacks(execute=True):
            tarefa = trabalho.criar_tarefa(self.organizacao, "Ligar", self.ana, card=card, responsavel=self.bia)
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.concluir_tarefa(tarefa, self.bia)
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.criar_tarefa(self.organizacao, "Particular", self.ana, card=card, privada=True)
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.criar_tarefa(self.organizacao, "Solta", self.ana)
        self.assertEqual(self.eventos()[2:], ["tarefa.criada", "tarefa.concluida", "tarefa.criada"])
        concluida = self.webhook.entregas.get(evento="tarefa.concluida").corpo["dados"]
        self.assertEqual((concluida["tarefa"]["titulo"], concluida["card"]["numero"]), ("Ligar", card.numero))
        self.assertIsNone(self.webhook.entregas.filter(evento="tarefa.criada").order_by("pk").last().corpo["dados"]["card"])

    def test_o_que_fica_de_fora(self):
        card = self.card()
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.editar_card(card, self.ana, secreto=True)
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.comentar(card, self.ana, "Segredo")
        self.assertNotIn("card.comentado", self.eventos())
        self.assertNotIn("card.editado", self.eventos())

    def test_quais_webhooks(self):
        so_comentarios = Webhook.objects.create(
            organizacao=self.organizacao, nome="Chat", url=ENDERECO, eventos=["card.comentado"]
        )
        outro = fluxo(self.organizacao, self.ana, nome="Produção")
        so_producao = Webhook.objects.create(
            organizacao=self.organizacao, nome="Produção", url=ENDERECO, eventos=["card.criado", "card.movido"],
            fluxo=outro, fluxo_nome=outro.nome,
        )
        desligado = Webhook.objects.create(
            organizacao=self.organizacao, nome="Velho", url=ENDERECO, eventos=list(Evento.values), ativo=False
        )
        self.card()
        # the card is already in its column when the deliveries are queued, after the commit
        self.card("Peça", coluna=outro.colunas.first())
        self.assertEqual(self.eventos(so_comentarios), [])
        self.assertEqual(self.eventos(so_producao), ["card.criado", "card.movido"])
        self.assertEqual(self.eventos(desligado), [])
        # a deleted flow: nothing, instead of everything
        outro.delete()
        self.card("Depois")
        self.assertEqual(self.eventos(so_producao), ["card.criado", "card.movido"])
        so_producao.refresh_from_db()
        self.assertTrue(so_producao.fluxo_apagado)

    def test_modulo_desligado(self):
        self.organizacao.estado_dos_modulos = {"api": True}
        self.organizacao.save()
        self.card()
        self.assertEqual(self.eventos(), [])

    def test_automacao(self):
        with trabalho.por_automacao("Entrada: avisar"), self.captureOnCommitCallbacks(execute=True):
            trabalho.criar_card(self.organizacao, "Pela regra", None, coluna=self.entrada)
        corpo = self.webhook.entregas.first().corpo
        self.assertIsNone(corpo["autor"])
        self.assertEqual(corpo["automacao"], "Entrada: avisar")

    def test_um_problema_nao_quebra_a_pagina(self):
        with mock.patch("webhooks.eventos.interessados", side_effect=RuntimeError), self.assertLogs("webhooks.eventos"):
            card = self.card()
        self.assertTrue(card.pk)


class EntregaTestes(Base):
    def setUp(self):
        super().setUp()
        self.card()
        self.item = self.webhook.entregas.get(evento="card.criado")

    def enviar(self, *respostas):
        with mock.patch("webhooks.entrega._abridor.open", side_effect=list(respostas)) as abrir:
            entrega.enviar_pendentes()
        self.item.refresh_from_db()
        self.webhook.refresh_from_db()
        return abrir

    def vencer(self):
        Entrega.objects.filter(pk=self.item.pk).update(proxima_tentativa_em=timezone.now())

    def test_entregue(self):
        abrir = self.enviar(Resposta(204), Resposta(204))
        self.assertEqual(abrir.call_count, 2)
        pedido = abrir.call_args_list[0].args[0]
        self.assertEqual(pedido.full_url, ENDERECO)
        self.assertEqual(pedido.get_method(), "POST")
        self.assertEqual(pedido.get_header("X-cardume-evento"), "card.criado")
        self.assertEqual(pedido.get_header("X-cardume-entrega"), str(self.item.codigo))
        corpo = json.loads(pedido.data)
        self.assertEqual(corpo["evento"], "card.criado")
        # the other system checks the signature with the secret
        momento, resumo = (parte.split("=", 1)[1] for parte in pedido.get_header("X-cardume-assinatura").split(","))
        esperado = hmac.new(self.webhook.segredo.encode(), f"{momento}.".encode() + pedido.data, hashlib.sha256)
        self.assertTrue(hmac.compare_digest(resumo, esperado.hexdigest()))
        self.assertEqual((self.item.situacao, self.item.tentativas, self.item.ultimo_status), ("entregue", 1, 204))
        self.assertIsNone(self.item.proxima_tentativa_em)

    def test_novas_tentativas(self):
        Entrega.objects.exclude(pk=self.item.pk).delete()
        self.enviar(falha_http(500))
        self.assertEqual((self.item.situacao, self.item.tentativas, self.item.ultimo_status), ("pendente", 1, 500))
        self.assertIn("500", self.item.ultimo_erro)
        self.assertAlmostEqual(self.item.proxima_tentativa_em, timezone.now() + timedelta(minutes=1), delta=timedelta(seconds=5))
        # not yet: nothing is sent
        self.assertEqual(self.enviar().call_count, 0)
        for numero in range(2, entrega.MAXIMO_DE_TENTATIVAS + 1):
            self.vencer()
            self.enviar(urllib.error.URLError("Connection refused"))
            self.assertEqual(self.item.tentativas, numero)
        self.assertEqual((self.item.situacao, self.item.ultimo_erro), ("falhou", "Connection refused"))
        self.assertEqual(self.webhook.falhas_seguidas, 1)

    def test_desliga_depois_de_varias_falhas(self):
        Entrega.objects.exclude(pk=self.item.pk).delete()
        Webhook.objects.filter(pk=self.webhook.pk).update(falhas_seguidas=entrega.FALHAS_PARA_DESLIGAR - 1)
        Entrega.objects.filter(pk=self.item.pk).update(tentativas=entrega.MAXIMO_DE_TENTATIVAS - 1)
        outra = Entrega.objects.create(
            webhook=self.webhook, evento="card.editado", corpo={}, proxima_tentativa_em=timezone.now() + timedelta(hours=1)
        )
        self.enviar(falha_http(410))
        self.assertFalse(self.webhook.ativo)
        self.assertEqual(self.webhook.motivo, "falhas")
        outra.refresh_from_db()
        self.assertEqual(outra.situacao, "falhou")
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="webhook_desligado", autor=None).exists())

    def test_sucesso_zera_as_falhas(self):
        Webhook.objects.filter(pk=self.webhook.pk).update(falhas_seguidas=3)
        self.enviar(Resposta(200), Resposta(200))
        self.assertEqual(self.webhook.falhas_seguidas, 0)

    def test_redirecionamento_nao_e_seguido(self):
        abrir = mock.patch("webhooks.entrega._abridor.open")
        # the opener without redirects turns a 302 into an error
        self.assertIsNone(entrega._SemRedirecionar().redirect_request(None, None, 302, "", {}, "https://outro/"))
        with abrir as falso:
            falso.side_effect = [falha_http(302)] * 2
            entrega.enviar_pendentes()
        self.item.refresh_from_db()
        self.assertEqual((self.item.situacao, self.item.ultimo_status), ("pendente", 302))

    @override_settings(WEBHOOKS_REDE_INTERNA=False)
    def test_destino_recusado_na_hora_de_enviar(self):
        with mock.patch("webhooks.destino.socket.getaddrinfo", return_value=[(None, None, None, "", ("10.0.0.5", 443))]):
            abrir = self.enviar()
        self.assertEqual(abrir.call_count, 0)
        self.assertIn("rede interna", self.item.ultimo_erro)

    def test_modulo_ou_webhook_desligado(self):
        self.organizacao.estado_dos_modulos = {"api": True}
        self.organizacao.save()
        self.assertEqual(self.enviar().call_count, 0)
        self.assertEqual(self.item.situacao, "falhou")

    def test_historico(self):
        Entrega.objects.filter(pk=self.item.pk).update(
            situacao="entregue", criada_em=timezone.now() - timedelta(days=entrega.DIAS_DE_HISTORICO + 1)
        )
        with mock.patch("webhooks.entrega._abridor.open", return_value=Resposta(200)):
            entrega.enviar_pendentes()
        self.assertFalse(Entrega.objects.filter(pk=self.item.pk).exists())

    def test_uma_quebrada_nao_para_as_outras(self):
        with mock.patch("webhooks.entrega.tentar", side_effect=[RuntimeError, None]), self.assertLogs("webhooks.entrega"):
            self.assertEqual(entrega.enviar_pendentes(), 2)


class PaginasTestes(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def test_so_quem_gerencia(self):
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(reverse("webhooks:lista", args=[self.slug])).status_code, 403)
        self.organizacao.estado_dos_modulos = {}
        self.organizacao.save()
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse("webhooks:lista", args=[self.slug])).status_code, 404)

    def test_lista_e_configuracoes(self):
        self.card()
        resposta = self.client.get(reverse("webhooks:lista", args=[self.slug]))
        self.assertContains(resposta, "ERP")
        self.assertContains(resposta, "Tentando de novo")
        resposta = self.client.get(reverse("configuracoes", args=[self.slug]))
        self.assertContains(resposta, reverse("webhooks:lista", args=[self.slug]))

    def test_criar(self):
        resposta = self.client.post(
            reverse("webhooks:novo", args=[self.slug]),
            {"nome": "Planilha", "url": "https://planilha.example.com/", "eventos": ["card.criado", "card.status"], "fluxo": self.quadro.pk},
        )
        novo = Webhook.objects.get(nome="Planilha")
        self.assertRedirects(resposta, reverse("webhooks:webhook", args=[self.slug, novo.pk]))
        self.assertEqual((novo.eventos, novo.fluxo_nome, novo.criado_por), (["card.criado", "card.status"], "Comercial", self.ana))
        self.assertEqual(len(novo.segredo), 64)
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="webhook_criado").exists())
        resposta = self.client.get(reverse("webhooks:webhook", args=[self.slug, novo.pk]))
        self.assertContains(resposta, novo.segredo)

    @override_settings(WEBHOOKS_REDE_INTERNA=False)
    def test_endereco_invalido(self):
        resposta = self.client.post(
            reverse("webhooks:novo", args=[self.slug]), {"nome": "Local", "url": "http://localhost/", "eventos": ["card.criado"]}
        )
        self.assertContains(resposta, "https://")
        self.assertFalse(Webhook.objects.filter(nome="Local").exists())
        resposta = self.client.post(reverse("webhooks:novo", args=[self.slug]), {"nome": "Sem eventos", "url": ENDERECO})
        self.assertFalse(Webhook.objects.filter(nome="Sem eventos").exists())

    def test_maximo(self):
        with mock.patch("webhooks.servicos.MAXIMO_DE_WEBHOOKS", 1):
            resposta = self.client.post(
                reverse("webhooks:novo", args=[self.slug]), {"nome": "Outro", "url": ENDERECO, "eventos": ["card.criado"]}
            )
        self.assertContains(resposta, "já tem 1 webhooks")

    def test_desligar_e_religar(self):
        self.card()
        endereco = reverse("webhooks:webhook", args=[self.slug, self.webhook.pk])
        dados = {"nome": "ERP", "url": ENDERECO, "eventos": ["card.criado"]}
        self.client.post(endereco, dados)
        self.webhook.refresh_from_db()
        self.assertFalse(self.webhook.ativo)
        self.assertFalse(self.webhook.entregas.filter(situacao="pendente").exists())
        self.assertContains(self.client.get(endereco), "Desligado")
        Webhook.objects.filter(pk=self.webhook.pk).update(motivo="falhas", falhas_seguidas=5)
        self.client.post(endereco, {**dados, "ativo": "on"})
        self.webhook.refresh_from_db()
        self.assertEqual((self.webhook.ativo, self.webhook.motivo, self.webhook.falhas_seguidas), (True, "", 0))

    def test_testar(self):
        acao = reverse("webhooks:acao", args=[self.slug, self.webhook.pk])
        with mock.patch("webhooks.entrega._abridor.open", return_value=Resposta(200)):
            resposta = self.client.post(acao, {"acao": "testar"}, follow=True)
        self.assertContains(resposta, "Teste entregue")
        teste = self.webhook.entregas.get(evento="teste")
        self.assertEqual(teste.situacao, "entregue")
        self.assertEqual((teste.corpo["evento"], teste.corpo["autor"]["nome"], teste.corpo["dados"]), ("teste", "Ana Souza", {"webhook": "ERP"}))
        self.assertTrue(teste.corpo["quando"].endswith("Z"))
        with mock.patch("webhooks.entrega._abridor.open", side_effect=falha_http(404)):
            resposta = self.client.post(acao, {"acao": "testar"}, follow=True)
        self.assertContains(resposta, "não foi entregue")
        # a test is tried only once
        self.assertEqual(self.webhook.entregas.filter(evento="teste", situacao="falhou").count(), 1)
        self.assertEqual(self.webhook.falhas_seguidas, 0)

    def test_segredo_e_apagar(self):
        acao = reverse("webhooks:acao", args=[self.slug, self.webhook.pk])
        antes = self.webhook.segredo
        self.client.post(acao, {"acao": "segredo"})
        self.webhook.refresh_from_db()
        self.assertNotEqual(self.webhook.segredo, antes)
        resposta = self.client.post(acao, {"acao": "apagar"})
        self.assertRedirects(resposta, reverse("webhooks:lista", args=[self.slug]))
        self.assertFalse(Webhook.objects.exists())
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="webhook_apagado").exists())

    def test_reenviar(self):
        self.card()
        item = self.webhook.entregas.first()
        Entrega.objects.filter(pk=item.pk).update(situacao="falhou", tentativas=8, proxima_tentativa_em=None)
        endereco = reverse("webhooks:reenviar", args=[self.slug, item.pk])
        with mock.patch("webhooks.entrega._abridor.open", side_effect=falha_http(503)):
            resposta = self.client.post(endereco, follow=True)
        self.assertContains(resposta, "Ainda não deu")
        item.refresh_from_db()
        self.assertEqual((item.situacao, item.tentativas), ("pendente", 1))
        Entrega.objects.filter(pk=item.pk).update(situacao="falhou")
        with mock.patch("webhooks.entrega._abridor.open", return_value=Resposta(200)):
            resposta = self.client.post(endereco, follow=True)
        self.assertContains(resposta, "Entrega reenviada")
        Entrega.objects.filter(pk=item.pk).update(situacao="falhou")
        servicos.entrega.desligar(self.webhook)
        resposta = self.client.post(endereco, follow=True)
        self.assertContains(resposta, "Ligue o webhook")

    def test_entregas_na_pagina(self):
        self.card()
        resposta = self.client.get(reverse("webhooks:webhook", args=[self.slug, self.webhook.pk]))
        self.assertContains(resposta, "Card criado")
        self.assertContains(resposta, "&quot;evento&quot;: &quot;card.criado&quot;")
        outro = fluxo(self.organizacao, self.ana, nome="Produção")
        Webhook.objects.filter(pk=self.webhook.pk).update(fluxo=outro, fluxo_nome=outro.nome)
        outro.delete()
        self.assertContains(self.client.get(reverse("webhooks:webhook", args=[self.slug, self.webhook.pk])), "foi apagado")


class EnfileirarTestes(Base):
    def test_sem_interessados_nao_monta(self):
        montar = mock.Mock(return_value={})
        self.assertEqual(eventos.enfileirar(self.organizacao, "outra.coisa", None, set(), montar), [])
        montar.assert_not_called()
        self.assertEqual(len(eventos.enfileirar(self.organizacao, "card.criado", None, set(), montar)), 1)
        montar.assert_called_once()
