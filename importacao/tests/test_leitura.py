"""Reading spreadsheets and Trello boards, however they come."""

import io
import json
import zipfile
from datetime import date, datetime
from unittest import mock

from django.test import SimpleTestCase

from importacao import leitura
from importacao.leitura import ArquivoRecusado, ler

from .arquivos import quadro_do_trello, xlsx


class PlanilhasTestes(SimpleTestCase):
    def recusa(self, conteudo, motivo, nome="a.csv"):
        with self.assertRaisesMessage(ArquivoRecusado, motivo):
            ler(conteudo, nome)

    def test_csv_com_qualquer_separador_e_codificacao(self):
        for separador in ",;\t|":
            for codificacao in ("utf-8", "utf-8-sig", "cp1252", "utf-16"):
                with self.subTest(separador=separador, codificacao=codificacao):
                    texto = f'Título{separador}Situação\r\n"Pão; doce, ""bom"" | a\r\nquente"{separador}Início\r\n\r\nBolo{separador}\r\n'
                    tabela = ler(texto.encode(codificacao), "a.csv")
                    self.assertEqual(tabela.cabecalho, ["Título", "Situação"])
                    self.assertEqual(tabela.linhas, [['Pão; doce, "bom" | a\nquente', "Início"], ["Bolo", None]])
                    self.assertEqual(tabela.numeros, [2, 4])

    def test_csv_do_excel_que_diz_o_separador(self):
        self.assertEqual(ler(b"sep=;\r\nA;B\r\n1,5;2\r\n").linhas, [["1,5", "2"]])

    def test_uma_coluna_so(self):
        tabela = ler("Tarefa\nComprar pão\nVender, bolo\n".encode())
        self.assertEqual((tabela.cabecalho, tabela.linhas), (["Tarefa"], [["Comprar pão"], ["Vender, bolo"]]))

    def test_o_que_a_planilha_protege_contra_formulas_volta_como_era(self):
        self.assertEqual(ler(b"A,B\n'=1+1,'aspas\n'-x,#REF!\n").linhas, [["=1+1", "'aspas"], ["-x", None]])

    def test_o_banco_aceita_o_texto(self):
        self.assertEqual(ler(b"A,B\nx\x01y,ok\n").linhas, [["xy", "ok"]])

    def test_excel(self):
        conteudo = xlsx(
            ("Resumo", [["Só um título"]]),
            (
                "Projetos",
                [
                    ["Relatório de projetos"],
                    ["Gerado em", "ontem"],
                    ["Título", "Prazo", "Início", "Valor", None, "Pago", "Vazia"],
                    ["Site", date(2026, 3, 4), datetime(2026, 3, 4, 10, 30), 1500.5, "nota", True, None],
                    [],
                    ["Logo", None, None, 20.0, None, False, None],
                ],
            ),
            ("Clientes", [["Nome", "Email"], ["Padaria", "p@example.com"]]),
        )
        tabela = ler(conteudo, "a.xlsx")
        self.assertEqual(tabela.cabecalho, ["Título", "Prazo", "Início", "Valor", "Coluna E", "Pago"])
        self.assertEqual(
            tabela.linhas,
            [["Site", "2026-03-04", "2026-03-04T10:30:00", 1500.5, "nota", True], ["Logo", None, None, 20, None, False]],
        )
        self.assertEqual(tabela.numeros, [4, 6])
        self.assertIn("Projetos", tabela.avisos[0])

    def test_arquivos_que_nao_servem(self):
        self.recusa(b" \n ", "vazio")
        self.recusa(b"Titulo\n", "vazia")
        self.recusa(b"A,B\n,\n", "vazia")
        self.recusa(b"%PDF-1.7", "Não deu para ler")
        self.recusa(b"\x89PNG\r\n\x1a\n\x00\x00", "Não deu para ler")
        self.recusa(b"\xd0\xcf\x11\xe0antigo", ".xls")
        self.recusa(b"PK\x03\x04quebrado", "Não deu para ler esta planilha", "a.xlsx")
        self.recusa(xlsx(("Vazia", [["A"]])), "vazia", "a.xlsx")
        self.recusa(b'A,B\n"' + b"x" * 200_000 + b'",1\n', "Não deu para ler este CSV")
        self.recusa(b"A" + b",x" * 101 + b"\n" + b"1," * 101 + b"1\n", "colunas")

    def test_limite_de_linhas(self):
        with mock.patch.object(leitura, "MAXIMO_DE_LINHAS", 2):
            self.assertEqual(len(ler(b"A,B\n1,2\n3,4\n").linhas), 2)
            self.recusa(b"A,B\n1,2\n3,4\n5,6\n", "mais de 2 linhas")
            self.recusa(xlsx(("P", [["A", "B"], [1, 2], [3, 4], [5, 6]])), "mais de 2 linhas", "a.xlsx")
            self.recusa(quadro_do_trello(), "mais de 2 linhas", "a.json")

    def test_um_zip_que_abre_gigante_e_recusado_sem_abrir(self):
        saida = io.BytesIO()
        with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
            pacote.writestr("xl/workbook.xml", b"0" * (leitura.MAXIMO_ABERTO + 1))
        with mock.patch("openpyxl.load_workbook") as abrir:
            self.recusa(saida.getvalue(), "grande demais", "a.xlsx")
        abrir.assert_not_called()


class TrelloTestes(SimpleTestCase):
    def test_o_quadro(self):
        tabela = ler(quadro_do_trello(), "a.json")
        self.assertEqual((tabela.origem, tabela.nome), ("trello", "Estúdio Norte"))
        self.assertEqual(tabela.colunas, ["Ideias", "Fazendo", "Aprovação", "Pronto"])
        self.assertEqual(tabela.cabecalho[-3:], ["Valor", "Origem", "Pago"])
        self.assertEqual([linha[0] for linha in tabela.linhas], ["Folheto antigo", "Site da padaria", "Logo", "Campanha antiga"])
        site = tabela.linhas[1]
        self.assertIn("Com loja\n\nAnexos no Trello:\n- layout.png: https://trello.example/layout.png", site[1])
        self.assertEqual(site[2:], ["Fazendo", "Urgente, Verde", "Bia Lima, Caio Reis", "2026-03-05T01:30:00.000Z", None, 1500.5, "Indicação", True])
        self.assertEqual(tabela.linhas[2][6], "Finalizado")
        extra = tabela.extras[1]
        self.assertEqual(extra["tarefas"], [["Entrega", "Revisar", True], ["Entrega", "Publicar", False]])
        self.assertEqual(extra["comentarios"], [["Bia Lima", "2025-01-01", "Segue o layout"], ["Caio Reis", "2025-02-02", "Aprovado"]])
        self.assertEqual([extra["arquivado"] for extra in tabela.extras], [True, False, False, True])
        self.assertIn("1 arquivo anexado continua no Trello", tabela.avisos[0])

    def test_um_campo_sem_nome_ganha_um(self):
        tabela = ler(quadro_do_trello(customFields=[{"id": "f1", "name": " "}]), "a.json")
        self.assertEqual(tabela.cabecalho[-1], "Coluna H")

    def test_avisa_quando_o_trello_corta_as_acoes(self):
        tabela = ler(quadro_do_trello(actions=[{"type": "updateCard"}] * 1000), "a.json")
        self.assertIn("1.000 ações", tabela.avisos[-1])

    def test_outro_json_e_recusado(self):
        for conteudo in (b"{", b'{"a": 1}', b"[1]", b'{"cards": [1], "lists": []}', b'{"cards": [{"id": 1}], "lists": [{}]}'):
            with self.subTest(conteudo=conteudo), self.assertRaisesMessage(ArquivoRecusado, "não é de um quadro do Trello"):
                ler(conteudo, "a.json")
        with self.assertRaisesMessage(ArquivoRecusado, "não tem cards"):
            ler(quadro_do_trello(cards=[]), "a.json")

    def test_metade_de_um_caractere_nao_chega_ao_banco(self):
        conteudo = quadro_do_trello(cards=[{"id": "c", "name": "Oi \ud83d!", "idList": "l1"}])
        self.assertIn(b"\\ud83d", conteudo)
        self.assertEqual(ler(conteudo, "a.json").linhas[0][0], "Oi !")
        json.dumps(ler(conteudo).como_json()).encode()
