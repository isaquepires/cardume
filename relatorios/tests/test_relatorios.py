"""Flow reports: the metrics rebuilt from the timeline's move lines, the report page and the CSV."""

import csv
import io
from datetime import date, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation

from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from relatorios import metricas
from relatorios.templatetags.relatorios import duracao
from trabalho import servicos as trabalho
from trabalho.models import Card
from trabalho.tests.fabrica import fluxo, ler_xlsx, membro, membro_de, organizacao_com_admin

DIA = timedelta(days=1)


class RelatoriosTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana, colunas=("Entrada", "Fazendo", "Revisão", "Feito"))
        self.entrada, self.fazendo, self.revisao, self.feito = self.quadro.colunas.order_by("ordem")
        self.revisao.tempo_estimado_horas = 48
        self.revisao.save()
        self.fazendo.limite_wip = 1
        self.fazendo.save()
        self.urgente = trabalho.criar_tag(self.organizacao, "Urgente", "vermelho")
        self.agora = timezone.now()
        self.hoje = timezone.localdate()
        self.pagina = reverse("relatorios:fluxo", args=[self.slug, self.quadro.pk])
        self.planilha = reverse("relatorios:planilha", args=[self.slug, self.quadro.pk])

        # finished in 8 days: 2 in Entrada, 3 in Fazendo, 3 in Revisão (over the 2 expected)
        self.feito_a = self.card(
            "Site da padaria",
            [(self.entrada, 10), (self.fazendo, 8), (self.revisao, 5), (self.feito, 2)],
            lider=self.bia,
            tags=[self.urgente],
        )
        # still in Fazendo after 5 days in Entrada
        self.aberto = self.card("Folheto", [(self.entrada, 6), (self.fazendo, 1)], lider=self.bia)
        # recorded already finished: it counts as finished, without a lead time
        self.direto = self.card("Cartão de visita", [(self.feito, 3)])
        # finished 30 days ago in 10, left the flow, and came back 5 days ago
        self.voltou = self.card("Cardápio", [(self.entrada, 40), (self.feito, 30)])
        trabalho.desvincular_card(self.voltou.vinculos.get(), self.ana)
        self.datar(self.voltou, 29)
        trabalho.vincular_card(self.voltou, self.entrada, self.ana)
        self.datar(self.voltou, 5)

    def card(self, titulo, passos, lider=None, tags=()):
        """A card that entered the flow and then moved through the columns, each step as (column, days ago)."""
        card = trabalho.criar_card(self.organizacao, titulo, self.ana, coluna=passos[0][0])
        trabalho.editar_card(card, self.ana, lider=lider, equipe=[lider] if lider else [], tags=list(tags))
        self.datar(card, passos[0][1])
        vinculo = card.vinculos.get()
        for coluna, dias in passos[1:]:
            trabalho.mover_card(vinculo, coluna, self.ana)
            self.datar(card, dias)
        return card

    def datar(self, card, dias):
        # the lines the last step wrote are the only ones dated after the test began
        card.eventos.filter(quando__gte=self.agora).update(quando=self.agora - dias * DIA)

    def relatorio(self, usuario=None, de=None):
        membro = Membro.objects.get(organizacao=self.organizacao, usuario=usuario or self.ana)
        return metricas.calcular(self.quadro, membro, de or self.hoje - 89 * DIA, self.hoje)

    def test_passagens(self):
        passagens = {
            (passagem.card_id, passagem.entrou): passagem
            for passagem in metricas.passagens(self.quadro, Card.objects.all(), self.agora + DIA)
        }
        self.assertEqual(len(passagens), 5, "the card that came back has two stays in the flow")
        feito = passagens[(self.feito_a.pk, self.agora - 10 * DIA)]
        self.assertEqual(feito.lead_time, 8 * DIA)
        self.assertEqual([estadia.duracao(self.agora) for estadia in feito.estadias], [2 * DIA, 3 * DIA, 3 * DIA, 2 * DIA])
        self.assertIsNone(passagens[(self.direto.pk, self.agora - 3 * DIA)].lead_time)
        antes = passagens[(self.voltou.pk, self.agora - 40 * DIA)]
        self.assertEqual((antes.lead_time, antes.saiu), (10 * DIA, self.agora - 29 * DIA))
        self.assertIsNone(passagens[(self.voltou.pk, self.agora - 5 * DIA)].terminou)

    def test_passagens_com_a_linha_do_tempo_incompleta(self):
        # a card whose entering line is gone, and one linked twice with no line for leaving in between
        self.feito_a.eventos.filter(tipo="vinculado").delete()
        trabalho.desvincular_card(self.aberto.vinculos.get(), self.ana)
        self.aberto.eventos.filter(tipo="desvinculado").delete()
        trabalho.vincular_card(self.aberto, self.entrada, self.ana)
        passagens = metricas.passagens(self.quadro, Card.objects.filter(pk__in=[self.feito_a.pk, self.aberto.pk]), self.agora + DIA)
        sem_entrada, primeira, segunda = passagens
        self.assertEqual((sem_entrada.entrou, sem_entrada.lead_time), (None, None))
        self.assertEqual(sem_entrada.terminou, self.agora - 2 * DIA)
        self.assertIsNotNone(primeira.saiu)
        self.assertIsNone(segunda.saiu)
        # a line for leaving a stay the timeline never shows starting is ignored
        sozinho = trabalho.criar_card(self.organizacao, "Sem começo", self.ana, coluna=self.entrada)
        sozinho.eventos.filter(tipo="vinculado").delete()
        trabalho.desvincular_card(sozinho.vinculos.get(), self.ana)
        self.assertEqual(metricas.passagens(self.quadro, Card.objects.filter(pk=sozinho.pk), self.agora + DIA), [])

    def test_metricas(self):
        relatorio = self.relatorio()
        self.assertEqual(len(relatorio.terminadas), 3)
        self.assertEqual(sorted(relatorio.lead_times), [8 * DIA, 10 * DIA])
        self.assertEqual((relatorio.lead_time_mediano, relatorio.lead_time_85), (9 * DIA, 10 * DIA))
        self.assertEqual(sum(item["total"] for item in relatorio.vazao), 3)
        self.assertTrue(all(item["semanal"] for item in relatorio.vazao))

        por_coluna = {item["coluna"]: item for item in relatorio.por_coluna}
        self.assertNotIn(self.feito, por_coluna, "time in a done column is not part of the work")
        self.assertEqual((por_coluna[self.entrada]["mediana"], por_coluna[self.entrada]["estadias"]), (5 * DIA, 3))
        self.assertEqual((por_coluna[self.revisao]["mediana"], por_coluna[self.revisao]["previsto"]), (3 * DIA, 2 * DIA))

        wip = {item["coluna"]: (item["total"], item["limite"]) for item in relatorio.wip}
        self.assertEqual(wip, {self.entrada: (1, None), self.fazendo: (1, 1), self.revisao: (0, None)})
        self.assertEqual(relatorio.em_andamento, 2)

        # a shorter period leaves out what finished before it
        self.assertEqual(len(self.relatorio(de=self.hoje - 6 * DIA).terminadas), 2)

    def test_so_o_que_a_pessoa_ve(self):
        secreto = self.card("Segredo", [(self.entrada, 4), (self.feito, 1)])
        trabalho.editar_card(secreto, self.ana, secreto=True)
        self.assertEqual(len(self.relatorio().terminadas), 4)
        self.assertEqual(len(self.relatorio(self.bia).terminadas), 3)

    def test_comparacoes(self):
        comparacoes = metricas.comparacoes(self.relatorio())
        lideres = {item["chave"]: (item["terminados"], item["mediana"], item["abertos"]) for item in comparacoes["lider"]}
        self.assertEqual(lideres, {self.bia: (1, 8 * DIA, 1), None: (2, 10 * DIA, 1)})
        self.assertEqual(comparacoes["lider"][0]["chave"], None, "sorted by cards finished")
        self.assertEqual([(item["chave"], item["terminados"]) for item in comparacoes["tag"]], [(self.urgente, 1)])
        self.assertEqual([item["chave"] for item in comparacoes["equipe"]], [self.bia])

    def test_intervalos(self):
        semanas = metricas.intervalos(date(2026, 12, 2), date(2026, 12, 16))
        self.assertEqual(
            [(de, ate) for de, ate, _semanal in semanas],
            [(date(2026, 12, 2), date(2026, 12, 6)), (date(2026, 12, 7), date(2026, 12, 13)), (date(2026, 12, 14), date(2026, 12, 16))],
        )
        meses = metricas.intervalos(date(2025, 10, 15), date(2026, 2, 5))
        self.assertEqual([de for de, _ate, _semanal in meses], [date(2025, 10, 15), date(2025, 11, 1), date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)])
        self.assertEqual((meses[2][1], meses[-1][1], meses[0][2]), (date(2025, 12, 31), date(2026, 2, 5), False))

    def test_percentil_e_mediana(self):
        self.assertIsNone(metricas.percentil([], 0.85))
        self.assertEqual(metricas.percentil(list(range(1, 11)), 0.85), 9)
        self.assertEqual(metricas.percentil([4], 0.85), 4)
        self.assertEqual(metricas.mediana([1, 2, 3, 4]), 2.5)
        self.assertIsNone(metricas.mediana([]))

    def test_duracao(self):
        with translation.override("pt-br"):
            self.assertEqual(duracao(None), "—")
            self.assertEqual(duracao(timedelta(seconds=40)), "1 minuto")
            self.assertEqual(duracao(timedelta(minutes=30)), "30 minutos")
            self.assertEqual(duracao(timedelta(hours=1)), "1 hora")
            self.assertEqual(duracao(timedelta(hours=36)), "36 horas")
            self.assertEqual(duracao(timedelta(days=3, hours=12)), "3,5 dias")
            self.assertEqual(duracao(timedelta(days=12, hours=5)), "12 dias")
        with translation.override("en"):
            self.assertEqual(duracao(timedelta(days=3, hours=12)), "3.5 days")

    def test_pagina(self):
        self.client.force_login(self.bia)
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, "Cards terminados por semana")
        self.assertContains(pagina, "<dd>9,0 dias</dd>", html=True)
        self.assertContains(pagina, "acima do previsto")
        self.assertContains(pagina, "acima do limite", count=0)
        self.assertContains(pagina, 'style="--altura: ', msg_prefix="sizes are written without the decimal comma")
        self.assertNotContains(pagina, "--altura: 33,")
        self.assertContains(pagina, "Sem líder")
        self.assertContains(self.client.get(self.pagina, {"dias": 365}), "Cards terminados por mês")

        escolhido = self.client.get(self.pagina, {"de": "2026-01-01", "ate": "2099-01-01"})
        self.assertEqual((escolhido.context["de"], escolhido.context["ate"]), (date(2026, 1, 1), self.hoje))
        for invalido in ({"de": "2026-12-10", "ate": "2026-12-01"}, {"de": "ontem", "ate": "hoje"}, {"de": "2026-02-31", "ate": "2026-03-01"}, {"dias": 7}):
            resposta = self.client.get(self.pagina, invalido)
            self.assertEqual((resposta.context["de"], resposta.context["dias"]), (self.hoje - 89 * DIA, 90), invalido)

        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk]))
        self.assertContains(quadro, self.pagina)

    def test_quem_pode_ver(self):
        convidada = membro(self.organizacao, "dora@example.com", papel=Membro.Papel.CONVIDADO)
        self.quadro.membros.add(convidada)
        self.client.force_login(convidada)
        self.assertEqual(self.client.get(self.pagina).status_code, 403)
        self.assertNotContains(self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk])), self.pagina)

        self.client.force_login(self.ana)
        self.quadro.modulos_desligados = ["relatorios"]
        self.quadro.save()
        self.assertEqual(self.client.get(self.pagina).status_code, 404)
        self.assertEqual(self.client.get(self.planilha).status_code, 404)
        self.assertNotContains(self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk])), self.pagina)
        self.quadro.modulos_desligados = []
        self.quadro.save()
        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(self.pagina).status_code, 404)

    def linhas(self, resposta):
        texto = resposta.content.decode()
        self.assertTrue(texto.startswith("﻿"))
        separador = ";" if texto.count(";") > texto.count(",") else ","
        return separador, list(csv.reader(io.StringIO(texto[1:]), delimiter=separador))

    def test_planilha(self):
        self.client.force_login(self.ana)
        resposta = self.client.get(self.planilha)
        self.assertIn(f"{self.hoje - 89 * DIA:%Y-%m-%d}-{self.hoje:%Y-%m-%d}.csv", resposta["Content-Disposition"])
        separador, linhas = self.linhas(resposta)
        self.assertEqual(separador, ";")
        cabecalho, *corpo = linhas
        self.assertEqual(cabecalho[-4:], ["Dias em Entrada", "Dias em Fazendo", "Dias em Revisão", "Dias em Feito"])
        self.assertEqual(len(corpo), 5, "one line per stay in the flow, the card that came back twice")
        site = next(linha for linha in corpo if linha[1] == "Site da padaria")
        self.assertEqual((site[2], site[3], site[4], site[6]), ("Ativo", "Feito", "Bia Lima", "Urgente"))
        self.assertEqual(site[11:], ["8,0", "2,0", "3,0", "3,0", "2,0"])
        voltou = [linha for linha in corpo if linha[1] == "Cardápio"]
        self.assertEqual([linha[3] for linha in voltou], ["", "Entrada"], "the current column only on the current stay")

        # a stay that ended before the period is left out
        _separador, linhas = self.linhas(self.client.get(self.planilha, {"de": f"{self.hoje - 7 * DIA}", "ate": f"{self.hoje}"}))
        self.assertEqual(len(linhas) - 1, 4)

        self.client.cookies["django_language"] = "en"
        separador, linhas = self.linhas(self.client.get(self.planilha))
        self.assertEqual(separador, ",")
        site = next(linha for linha in linhas if linha[1] == "Site da padaria")
        self.assertEqual(site[11], "8.0")

        # the same lines as an Excel workbook, with numbers and dates as such
        self.assertContains(self.client.get(self.pagina), "Download the cards as Excel")
        resposta = self.client.get(reverse("relatorios:planilha_excel", args=[self.slug, self.quadro.pk]))
        self.assertIn(f"{self.hoje:%Y-%m-%d}.xlsx", resposta["Content-Disposition"])
        cabecalho, *corpo = ler_xlsx(resposta.content)
        self.assertEqual(cabecalho[11], "Lead time (days)")
        self.assertEqual(len(corpo), 5)
        site = next(linha for linha in corpo if linha[1] == "Site da padaria")
        self.assertEqual(site[11:], ["8.0", "2.0", "3.0", "3.0", "2.0"])
        self.assertTrue(float(site[8]) > 40000, "the day it entered the flow is a date")

    def test_o_que_foi_importado_ja_pronto_nao_terminou_hoje(self):
        antes = metricas.calcular(self.quadro, membro_de(self.organizacao, self.ana), self.hoje - 7 * DIA, self.hoje)
        pronto, por_fazer = trabalho.criar_cards_em_lote(
            self.organizacao,
            [trabalho.CardNovo("Pronto lá", coluna=self.feito), trabalho.CardNovo("Por fazer", coluna=self.entrada)],
            self.ana,
            "importou o card.",
        )
        depois = metricas.calcular(self.quadro, membro_de(self.organizacao, self.ana), self.hoje - 7 * DIA, self.hoje)
        self.assertEqual(len(depois.terminadas), len(antes.terminadas))
        self.assertEqual(depois.em_andamento, antes.em_andamento + 1)
        # what is worked on here counts as usual
        trabalho.mover_card(por_fazer.vinculos.get(), self.feito, self.ana)
        final = metricas.calcular(self.quadro, membro_de(self.organizacao, self.ana), self.hoje - 7 * DIA, self.hoje + DIA)
        self.assertEqual(len(final.terminadas), len(antes.terminadas) + 1)
