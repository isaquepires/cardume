"""Reading the cells of files made elsewhere."""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase
from django.utils import translation

from modulos.importacao import Leitor, NaoEntendido, normalizar, ordem_das_datas


def gente(nome, email):
    return SimpleNamespace(nome=nome, email=email)


class LeitorTestes(SimpleTestCase):
    def setUp(self):
        self.bia, self.joao = gente("Bia Lima", "bia@example.com"), gente("João Sá", "Joao@example.com")
        self.leitor = Leitor([self.bia, self.joao, gente("Ana", "ana@example.com"), gente("Ana", "ana2@example.com")])

    def nao_entende(self, ler, *valores):
        for valor in valores:
            with self.subTest(valor=valor), self.assertRaises(NaoEntendido):
                ler(valor)

    def test_nomes_escritos_de_outro_jeito_sao_o_mesmo(self):
        self.assertEqual(normalizar("  Data de Conclusão: "), "data de conclusao")
        self.assertEqual(normalizar("to-do"), "to do")
        self.assertEqual(normalizar("完了"), "完了")

    def test_datas(self):
        for valor, esperada in {
            "2026-03-04": date(2026, 3, 4),
            "2026/3/4": date(2026, 3, 4),
            "2026-03-04 18:30": date(2026, 3, 4),
            "2026-03-05T01:30:00.000Z": date(2026, 3, 4),  # still the 4th in São Paulo
            "04/03/2026": date(2026, 3, 4),
            "4.3.26": date(2026, 3, 4),
            "04/03/2026 10:00": date(2026, 3, 4),
            "4 de março de 2026": date(2026, 3, 4),
            "Mar 4, 2026": date(2026, 3, 4),
            "Wed, 04 Mar 2026": date(2026, 3, 4),
            "4-dez-26": date(2026, 12, 4),
            46085: date(2026, 3, 4),
        }.items():
            with self.subTest(valor=valor):
                self.assertEqual(self.leitor.data(valor), esperada)
        self.assertEqual(Leitor(ordem="mdy").data("04/03/2026"), date(2026, 4, 3))
        self.assertIsNone(self.leitor.data(None))
        self.nao_entende(self.leitor.data, "amanhã", "31/02/2026", "12", 12, True, "março", "2026")

    def test_a_ordem_do_dia_e_do_mes_vem_das_datas_sem_duvida(self):
        self.assertEqual(ordem_das_datas(["03/04/2026", "12/25/2026", None, 5]), "mdy")
        self.assertEqual(ordem_das_datas(["03/04/2026", "25/12/2026"]), "dmy")
        self.assertEqual(ordem_das_datas(["03/04/2026"]), "dmy")
        with translation.override("en"):
            self.assertEqual(ordem_das_datas(["03/04/2026"]), "mdy")

    def test_numeros(self):
        for valor, esperado in {
            "R$ 1.234,56": "1234.56",
            "$1,234.56": "1234.56",
            "1.234": "1234",
            "1,5": "1.5",
            "0.125": "0.125",
            "1.234.567": "1234567",
            "-10": "-10",
            12.5: "12.5",
            7: "7",
        }.items():
            with self.subTest(valor=valor):
                self.assertEqual(self.leitor.numero(valor), Decimal(esperado))
        with translation.override("en"):
            self.assertEqual(self.leitor.numero("1,234"), Decimal("1234"))
            self.assertEqual(self.leitor.numero("1.234"), Decimal("1.234"))
        self.assertIsNone(self.leitor.numero(""))
        self.nao_entende(self.leitor.numero, "a combinar", True, "1-2")

    def test_sim_ou_nao(self):
        for valor in (True, "Sim", "yes", "x", 1):
            self.assertIs(self.leitor.sim_ou_nao(valor), True)
        for valor in (False, "Não", "no", 0):
            self.assertIs(self.leitor.sim_ou_nao(valor), False)
        self.assertIsNone(self.leitor.sim_ou_nao(None))
        self.nao_entende(self.leitor.sim_ou_nao, "talvez")

    def test_pessoas_pelo_email_ou_pelo_nome_completo(self):
        for valor in ("BIA@example.com", "bia lima", "Bia Lima <bia@example.com>", "Bia Lima <outro@example.net>"):
            with self.subTest(valor=valor):
                self.assertIs(self.leitor.pessoa(valor), self.bia)
        self.assertIs(self.leitor.pessoa("Joao Sa"), self.joao)
        self.assertIsNone(self.leitor.pessoa(None))
        # two people are called Ana, and part of a name does not tell who it is
        self.nao_entende(self.leitor.pessoa, "Ana", "Bia", "carla@example.com")

    def test_listas_e_linhas(self):
        self.assertEqual(self.leitor.lista("a, b;c | d\ne,"), ["a", "b", "c", "d", "e"])
        self.assertEqual(self.leitor.linhas("- a\n\n* b, c\n• d"), ["a", "b, c", "d"])
