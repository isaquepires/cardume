"""Custom fields filled from the columns of an imported file."""

from datetime import date
from decimal import Decimal

from campos import importacao
from campos.models import Campo, Valor
from modulos.campos.leitura import ler_novo
from modulos.importacao import Leitor, NaoEntendido
from organizacoes.models import Membro
from trabalho import servicos as trabalho
from trabalho.tests.fabrica import membro, membro_de

from .test_campos import Base, Tipo


class ImportacaoTestes(Base):
    def setUp(self):
        super().setUp()
        self.leitor = Leitor([self.bia])

    def destino(self, campo):
        return {d.codigo: d for d in importacao.destinos(self.comercial, membro_de(self.organizacao, self.ana))}[f"campos.{campo.pk}"]

    def test_cada_tipo_le_e_grava_o_que_aceita(self):
        for tipo, entrada, esperado, recusado in (
            (Tipo.TEXTO, 12, "12", "x" * 501),
            (Tipo.PARAGRAFO, "a\nb", "a\nb", "x" * 5001),
            (Tipo.NUMERO, "R$ 1.500,50", Decimal("1500.50"), "a combinar"),
            (Tipo.NUMERO, 7, Decimal("7.00"), 10**14),
            (Tipo.DATA, "04/03/2026", date(2026, 3, 4), "logo"),
            (Tipo.SIM_NAO, "sim", True, "talvez"),
            (Tipo.LINK, "https://example.com/a", "https://example.com/a", "javascript:alert(1)"),
            (Tipo.PESSOA, "Bia Lima", self.bia, "Caio"),
        ):
            with self.subTest(tipo=tipo, entrada=entrada):
                campo = self.campo(f"Campo {tipo} {entrada}", tipo)
                destino = self.destino(campo)
                lido = destino.ler(entrada, self.leitor)
                destino.gravar(self.comercial, campo.nome, {self.card: lido}, self.leitor, self.ana)
                self.assertEqual(Valor.objects.get(campo=campo).valor(), esperado)
                with self.assertRaises(NaoEntendido):
                    destino.ler(recusado, self.leitor)

    def test_listas(self):
        origem = self.campo("Origem", Tipo.LISTA, ["Indicação", "Site, redes"])
        canais = self.campo("Canais", Tipo.VARIAS, ["Loja", "Web", "Rua, feira"])
        for campo, entrada, esperado in (
            (origem, "indicacao", ["Indicação"]),
            (canais, "web; loja; web", ["Loja", "Web"]),
            (canais, "Rua, feira", ["Rua, feira"]),
        ):
            with self.subTest(entrada=entrada):
                Valor.objects.all().delete()
                destino = self.destino(campo)
                destino.gravar(self.comercial, "", {self.card: destino.ler(entrada, self.leitor)}, self.leitor, self.ana)
                self.assertEqual(sorted(Valor.objects.get(campo=campo).opcoes.values_list("nome", flat=True)), esperado)
        with self.assertRaises(NaoEntendido):
            self.destino(canais).ler("Loja, Lua", self.leitor)

    def novo(self, *valores, nome="Coluna"):
        cards = [trabalho.criar_card(self.organizacao, f"Card {i}", self.ana) for i in range(len(valores))]
        ana = membro_de(self.organizacao, self.ana)
        destino = {d.codigo: d for d in importacao.destinos(None, ana)}["campos.novo"]
        lidos = {card: destino.ler(valor, self.leitor) for card, valor in zip(cards, valores, strict=True)}
        destino.gravar(self.comercial, nome, lidos, self.leitor, self.ana)
        campo = Campo.objects.latest("pk")
        self.assertEqual(campo.valores.count(), len(valores))
        return campo

    def test_o_tipo_do_campo_novo_vem_dos_valores(self):
        for valores, tipo in (
            ([1, 2.5], Tipo.NUMERO),
            (["R$ 10,00", "1.234,50"], Tipo.NUMERO),
            (["2026-03-04", "05/03/2026"], Tipo.DATA),
            (["sim", "Não"], Tipo.SIM_NAO),
            ([True, False], Tipo.SIM_NAO),
            (["https://example.com", "http://example.com/a"], Tipo.LINK),
            (["Site", "Loja", "site", "Loja"], Tipo.LISTA),
            (["um", "dois", "três"], Tipo.TEXTO),
            (["12 meses", "24 meses", "6 meses"], Tipo.TEXTO),
            (["11 98765-4321", "(11) 3333-4444"], Tipo.TEXTO),
            (["01310-100", "04001"], Tipo.TEXTO),
            ([11987654321, 11912345678], Tipo.TEXTO),
            (["curto", "x" * 201], Tipo.PARAGRAFO),
            (["https://", "x"], Tipo.TEXTO),
        ):
            with self.subTest(valores=valores):
                self.assertEqual(self.novo(*valores).tipo, tipo)

    def test_o_nome_nao_repete(self):
        self.assertEqual(self.novo("a", nome="Origem " + "x" * 60).nome, "Origem " + "x" * 53)
        self.assertEqual(self.novo("a", nome="Origem " + "x" * 60).nome, "Origem " + "x" * 49 + " (2)")

    def test_campo_novo_so_para_quem_configura_o_fluxo(self):
        membro(self.organizacao, "caio@example.com", Membro.Papel.CONVIDADO)
        convidado = Membro.objects.get(usuario__email="caio@example.com")
        self.assertEqual(importacao.destinos(None, convidado), [])
        with self.assertRaises(NaoEntendido):
            ler_novo("x" * 5001, self.leitor)
