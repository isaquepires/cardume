import csv
import io
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone, translation

from organizacoes import servicos as organizacoes
from trabalho import planilhas, servicos

from .fabrica import fluxo, ler_xlsx, membro, organizacao_com_admin


def exemplo():
    tabela = planilhas.Planilha(nome="Relatório: Vendas", titulo="Vendas/2026 [teste]", cabecalho=["#", "Título", "Prazo", "Quando", "Dias", "Horas"])
    tabela.adicionar([1, "=1+1 <b>&", date(2026, 12, 17), datetime(2026, 12, 17, 14, 30, tzinfo=ZoneInfo("UTC")), Decimal("2.5"), Decimal("1.50")])
    tabela.adicionar([2, "Linha\x07 1\nLinha 2", None, None, None, Decimal("10")])
    return tabela


class PlanilhasTestes(TestCase):
    def test_colunas(self):
        self.assertEqual([planilhas._coluna(n) for n in (0, 25, 26, 51, 701, 702)], ["A", "Z", "AA", "AZ", "ZZ", "AAA"])

    def test_csv(self):
        with translation.override("pt-br"):
            resposta = planilhas.resposta(exemplo(), "csv")
        self.assertEqual(resposta["Content-Type"], "text/csv; charset=utf-8")
        self.assertEqual(resposta["Content-Disposition"], 'attachment; filename="relatorio-vendas.csv"')
        texto = resposta.content.decode()
        self.assertTrue(texto.startswith("﻿"))
        linhas = list(csv.reader(io.StringIO(texto[1:]), delimiter=";"))
        self.assertEqual(linhas[1], ["1", "'=1+1 <b>&", "17/12/2026", "17/12/2026 11:30", "2,5", "1,50"])
        self.assertEqual(linhas[2], ["2", "Linha 1\nLinha 2", "", "", "", "10"])
        with translation.override("en"):
            texto = planilhas.resposta(exemplo(), "csv").content.decode()
        self.assertEqual(list(csv.reader(io.StringIO(texto[1:])))[1][4:], ["2.5", "1.50"])

    def test_xlsx(self):
        resposta = planilhas.resposta(exemplo(), "xlsx")
        self.assertEqual(resposta["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertEqual(resposta["Content-Disposition"], 'attachment; filename="relatorio-vendas.xlsx"')
        with zipfile.ZipFile(io.BytesIO(resposta.content)) as arquivo:
            self.assertEqual(
                sorted(arquivo.namelist()),
                ["[Content_Types].xml", "_rels/.rels", "xl/_rels/workbook.xml.rels", "xl/styles.xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml"],
            )
            pasta = arquivo.read("xl/workbook.xml").decode()
            folha = arquivo.read("xl/worksheets/sheet1.xml").decode()
        # the sheet's name loses the characters a spreadsheet refuses
        self.assertIn('<sheet name="Vendas 2026 teste"', pasta)
        self.assertIn("'Vendas 2026 teste'!$A$1:$F$3", pasta)
        # the header is bold and stays in place, with a filter on each column
        self.assertIn('<c r="A1" t="inlineStr" s="1">', folha)
        self.assertIn('state="frozen"', folha)
        self.assertIn('<autoFilter ref="A1:F3"/>', folha)
        # text stays text, so a formula is never run; numbers, dates and moments keep their kinds
        self.assertIn("=1+1 &lt;b&gt;&amp;", folha)
        self.assertIn('<c r="C2" s="2"><v>46373</v></c>', folha)
        self.assertIn('<c r="D2" s="3"><v>46373.479167</v></c>', folha)  # 11:30 in São Paulo
        self.assertIn('<c r="E2" s="4"><v>2.5</v></c>', folha)
        self.assertIn('<c r="F2" s="5"><v>1.50</v></c>', folha)
        self.assertIn('<c r="F3"><v>10</v></c>', folha)
        self.assertEqual(
            ler_xlsx(resposta.content),
            [
                ["#", "Título", "Prazo", "Quando", "Dias", "Horas"],
                ["1", "=1+1 <b>&", "46373", "46373.479167", "2.5", "1.50"],
                ["2", "Linha 1\nLinha 2", "", "", "", "10"],
            ],
        )

    def test_aba_sem_nome(self):
        tabela = planilhas.Planilha(nome="", titulo="[]", cabecalho=["A"])
        tabela.adicionar([True])
        resposta = planilhas.resposta(tabela, "xlsx")
        self.assertEqual(resposta["Content-Disposition"], 'attachment; filename="planilha.xlsx"')
        with zipfile.ZipFile(io.BytesIO(resposta.content)) as arquivo:
            self.assertIn('<sheet name="Planilha"', arquivo.read("xl/workbook.xml").decode())
        self.assertEqual(ler_xlsx(resposta.content), [["A"], ["True"]], "a yes or no goes as text")
        self.assertEqual(planilhas.resposta(tabela, "csv").content.decode().splitlines()[1], "True")


class PlanilhaDaListaTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.quadro = fluxo(self.organizacao, self.ana)
        entrada, proposta, _fechado = self.quadro.colunas.order_by("ordem")
        self.banner = servicos.criar_card(self.organizacao, "Banner", self.ana, coluna=proposta)
        self.anuncio = servicos.criar_card(self.organizacao, "Anúncio", self.ana, coluna=entrada)
        self.prazo = timezone.localdate() + timedelta(days=30)
        servicos.editar_card(self.anuncio, self.ana, prazo=self.prazo, lider=self.bia, equipe=[self.ana, self.bia])
        servicos.criar_tarefa(self.organizacao, "Briefing", self.ana, card=self.anuncio)
        secreto = servicos.criar_card(self.organizacao, "Projeto secreto", self.ana, coluna=entrada)
        servicos.editar_card(secreto, self.ana, secreto=True)
        self.excel = reverse("trabalho:planilha_da_lista_excel", args=[self.slug, self.quadro.pk])
        self.csv = reverse("trabalho:planilha_da_lista", args=[self.slug, self.quadro.pk])

    def test_planilha_da_lista(self):
        self.client.force_login(self.bia)
        lista = self.client.get(reverse("trabalho:lista", args=[self.slug, self.quadro.pk]), {"ordem": "titulo"})
        self.assertContains(lista, f'href="{self.excel}?ordem=titulo"')
        self.assertContains(lista, f'href="{self.csv}?ordem=titulo"')

        resposta = self.client.get(self.excel, {"ordem": "titulo"})
        self.assertIn(f'filename="comercial-{timezone.localdate().isoformat()}.xlsx"', resposta["Content-Disposition"])
        cabecalho, *linhas = ler_xlsx(resposta.content)
        self.assertEqual(
            cabecalho[:11],
            ["Número", "Título", "Coluna", "Status", "Líder", "Equipe", "Tags", "Prazo", "Tarefas concluídas", "Tarefas", "Criado em"],
        )
        self.assertEqual([linha[1] for linha in linhas], ["Anúncio", "Banner"], "the list's order, without the secret card")
        anuncio = linhas[0]
        self.assertEqual(anuncio[:6], [str(self.anuncio.numero), "Anúncio", "Entrada", "Ativo", "Bia Lima", "Ana Souza, Bia Lima"])
        self.assertEqual(anuncio[7:10], [str((self.prazo - date(1899, 12, 30)).days), "0", "1"])

        # the board's filters
        _cabecalho, *linhas = ler_xlsx(self.client.get(self.excel, {"q": "ban"}).content)
        self.assertEqual([linha[1] for linha in linhas], ["Banner"])
        texto = self.client.get(self.csv, {"q": "ban"}).content.decode()
        self.assertEqual(list(csv.reader(io.StringIO(texto[1:]), delimiter=";"))[1][1], "Banner")

        # the list turned off takes its downloads with it
        organizacoes.escolher_recursos(self.organizacao, [], por=self.ana)
        self.assertEqual(self.client.get(self.excel).status_code, 404)
