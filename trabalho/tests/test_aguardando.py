"""The waiting status: a card that is open, but waiting for somebody."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from trabalho import consultas, cores, servicos
from trabalho import status as situacao
from trabalho.models import Card, Vinculo
from trabalho.tests.fabrica import fluxo, organizacao_com_admin

AGUARDANDO = Card.Status.AGUARDANDO


class AguardandoTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.entrada = self.fluxo.colunas.order_by("ordem").first()
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.entrada)
        servicos.editar_card(self.card, self.ana, lider=self.ana)
        self.client.force_login(self.ana)

    def url(self, nome, *args):
        return reverse(f"trabalho:{nome}", args=[self.organizacao.slug, *args])

    def desligar(self):
        self.organizacao.recursos_desligados = ["aguardando"]
        self.organizacao.save()
        self.card.refresh_from_db()

    def test_o_card_continua_em_aberto(self):
        self.client.post(self.url("alterar_status", self.card.numero), {"status": "aguardando"})
        self.card.refresh_from_db()
        self.assertEqual((self.card.status, self.card.finalizado_em, self.card.aberto), (AGUARDANDO, None, True))
        self.assertFalse(Vinculo.objects.filter(consultas.FEITO).exists())
        self.assertContains(self.client.get(self.url("painel")), "Site da padaria")
        self.assertContains(self.client.get(self.url("cards")), "Site da padaria")
        self.assertContains(self.client.get(self.url("cards") + "?status=aguardando"), "Site da padaria")
        self.assertNotContains(self.client.get(self.url("cards") + "?status=ativo"), "Site da padaria")
        self.assertContains(self.client.get(self.url("quadro", self.fluxo.pk)), "selo-aguardando")
        self.assertContains(self.client.get(self.url("card", self.card.numero)), "selo-aguardando")

        servicos.alterar_status(self.card, Card.Status.FINALIZADO, self.ana)
        self.assertIsNotNone(self.card.finalizado_em)
        servicos.alterar_status(self.card, AGUARDANDO, self.ana)
        self.assertIsNone(self.card.finalizado_em)

    def test_o_prazo_conta_e_o_tempo_na_coluna_nao(self):
        self.entrada.tempo_estimado_horas = 1
        self.entrada.save()
        Vinculo.objects.update(entrou_na_coluna_em=timezone.now() - timedelta(hours=5))
        Card.objects.update(status=AGUARDANDO)

        def sinais():
            return [sinal.chave for _vinculo, sinal in cores.do_nucleo(Vinculo.objects.select_related("card", "coluna"))]

        self.assertEqual(sinais(), [])
        Card.objects.update(prazo=timezone.localdate() - timedelta(days=1))
        self.assertEqual(sinais(), ["prazo"])
        self.assertTrue(Card.objects.get().atrasado)
        Card.objects.update(status=Card.Status.ATIVO)
        self.assertEqual(sinais(), ["prazo", "coluna"])

    def test_desligado_na_organizacao(self):
        self.desligar()
        for pagina in (self.url("card", self.card.numero), self.url("lista", self.fluxo.pk), self.url("cards")):
            self.assertNotContains(self.client.get(pagina), 'value="aguardando"')
        with self.assertRaises(ValidationError):
            servicos.alterar_status(self.card, AGUARDANDO, self.ana)
        self.assertEqual([valor for valor, _nome in situacao.para_procurar(self.organizacao)], ["aberto", "finalizado", "cancelado"])

        # the card that was already waiting stays so, still shows it, and can leave it
        Card.objects.update(status=AGUARDANDO)
        self.card.refresh_from_db()
        self.assertContains(self.client.get(self.url("card", self.card.numero)), 'value="aguardando" selected')
        self.assertFalse(servicos.alterar_status(self.card, AGUARDANDO, self.ana))
        self.assertTrue(servicos.alterar_status(self.card, Card.Status.ATIVO, self.ana))

    def test_em_lote(self):
        dados = {"acao": "status", "status": "aguardando", "vinculos": [self.card.vinculos.get().pk]}
        self.assertContains(self.client.post(self.url("lote", self.fluxo.pk), dados, follow=True), "1 card alterado")
        self.card.refresh_from_db()
        self.assertEqual(self.card.status, AGUARDANDO)
        Card.objects.update(status=Card.Status.ATIVO)
        self.desligar()
        self.assertContains(self.client.post(self.url("lote", self.fluxo.pk), dados, follow=True), "está desligado")
