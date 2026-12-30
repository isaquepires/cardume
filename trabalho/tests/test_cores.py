"""The color signals on the board: the core's own and how the ones of the modules are merged with them."""

from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from modulos import AMARELO, VERMELHO, Detalhe, SinalDeCor
from organizacoes.models import Membro
from trabalho import capas, cores, servicos
from trabalho.models import Card, Vinculo

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin


class CoresTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.quadro = fluxo(self.organizacao, self.ana)
        self.entrada = self.quadro.colunas.order_by("ordem").first()
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.entrada)

    def vinculo(self):
        return Vinculo.objects.select_related("card", "coluna").get(card=self.card)

    def pintado(self):
        [vinculo] = cores.pintar(self.organizacao, [self.vinculo()])
        return vinculo

    def test_sem_sinal(self):
        vinculo = self.pintado()
        self.assertEqual((vinculo.cor, vinculo.sinal_do_prazo, vinculo.sinais_de_cor), ("", None, []))

    def test_atrasado_e_vermelho_e_tempo_estourado_e_amarelo(self):
        Card.objects.filter(pk=self.card.pk).update(prazo=timezone.localdate() - timedelta(days=1))
        self.entrada.tempo_estimado_horas = 2
        self.entrada.save()
        Vinculo.objects.filter(card=self.card).update(entrou_na_coluna_em=timezone.now() - timedelta(hours=3))
        vinculo = self.pintado()
        self.assertEqual(vinculo.cor, VERMELHO)
        self.assertEqual(vinculo.sinal_do_prazo.cor, VERMELHO)
        self.assertTrue(vinculo.sinal_do_prazo.texto.startswith("Atrasado, "))
        self.assertEqual([(sinal.chave, sinal.cor) for sinal in vinculo.sinais_de_cor], [("coluna", AMARELO)])

    def test_card_que_nao_esta_ativo_nao_tem_sinal(self):
        Card.objects.filter(pk=self.card.pk).update(
            prazo=timezone.localdate() - timedelta(days=1), status=Card.Status.CANCELADO
        )
        self.assertEqual(self.pintado().cor, "")

    def test_vale_o_sinal_mais_forte_de_cada_chave(self):
        def dos_modulos(organizacao, vinculos):
            for vinculo in vinculos:
                yield vinculo, SinalDeCor("coluna", VERMELHO, "Muito tempo")
                yield vinculo, SinalDeCor("coluna", AMARELO, "Pouco tempo")
                yield vinculo, SinalDeCor("outro", AMARELO, "Outro")

        self.entrada.tempo_estimado_horas = 1
        self.entrada.save()
        Vinculo.objects.filter(card=self.card).update(entrou_na_coluna_em=timezone.now() - timedelta(hours=2))
        with mock.patch("trabalho.cores.sinais_de_cor", dos_modulos):
            vinculo = self.pintado()
        self.assertEqual([sinal.texto for sinal in vinculo.sinais_de_cor], ["Muito tempo", "Outro"])
        self.assertEqual(vinculo.cor, VERMELHO)

    def test_quadro_mostra_a_cor_e_o_motivo(self):
        Card.objects.filter(pk=self.card.pk).update(prazo=timezone.localdate() - timedelta(days=1))
        self.client.force_login(self.ana)
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.organizacao.slug, self.quadro.pk]))
        self.assertContains(quadro, "capa ativo sinal-vermelho")
        self.assertContains(quadro, 'class="capa-prazo sinal-texto-vermelho" title="Passou do prazo')


class DetalhesDaCapaTestes(TestCase):
    def test_linhas_dos_modulos(self):
        organizacao, ana = organizacao_com_admin()
        quadro = fluxo(organizacao, ana)
        card = servicos.criar_card(organizacao, "Site da padaria", ana, coluna=quadro.colunas.first())

        def dos_modulos(organizacao, vinculos):
            for vinculo in vinculos:
                yield vinculo, Detalhe("Origem", "Indicação")
                yield vinculo, Detalhe("Saldo", "10", permissao="fluxos.configurar")

        dora = membro(organizacao, "dora@example.com", Membro.Papel.CONVIDADO)
        links = Vinculo.objects.select_related("card", "coluna").filter(card=card)
        with mock.patch("trabalho.capas.detalhes_da_capa", dos_modulos):
            [vinculo] = capas.preparar(organizacao, links.all(), membro_de(organizacao, ana))
            [de_dora] = capas.preparar(organizacao, links.all(), membro_de(organizacao, dora))
        self.assertEqual([detalhe.rotulo for detalhe in vinculo.detalhes], ["Origem", "Saldo"])
        self.assertEqual(de_dora.detalhes, [Detalhe("Origem", "Indicação")])
        self.assertEqual(vinculo.cor, "")
        servicos.registrar_edicao(card, ana, [])
        self.assertFalse(card.eventos.filter(tipo="editado").exists())


class DatasDeOutroAnoTestes(TestCase):
    def test_tarefa_e_card_de_outro_ano_mostram_o_ano(self):
        organizacao, ana = organizacao_com_admin()
        quadro = fluxo(organizacao, ana)
        card = servicos.criar_card(organizacao, "Site da padaria", ana, coluna=quadro.colunas.first())
        hoje = timezone.localdate()
        ano_que_vem = hoje.replace(year=hoje.year + 1, day=min(hoje.day, 28))
        servicos.editar_card(card, ana, prazo=ano_que_vem)
        servicos.criar_tarefa(organizacao, "Renovar o domínio", ana, responsavel=ana, prazo=ano_que_vem)
        servicos.criar_tarefa(organizacao, "Pagar a conta", ana, responsavel=ana, prazo=hoje)
        self.client.force_login(ana)
        data_completa = ano_que_vem.strftime("%d/%m/%Y")
        tarefas = self.client.get(reverse("trabalho:tarefas", args=[organizacao.slug]))
        self.assertContains(tarefas, f"prazo {data_completa}")
        self.assertContains(tarefas, f"prazo {hoje.strftime('%d/%m')}<")
        quadro = self.client.get(reverse("trabalho:quadro", args=[organizacao.slug, quadro.pk]))
        self.assertContains(quadro, f">{data_completa}</span>")
