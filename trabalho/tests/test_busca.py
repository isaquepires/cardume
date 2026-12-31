"""The organization's one search: what it matches, how it answers and what it never shows."""

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from modulos.busca import palavras, sem_acentos, trecho
from organizacoes.models import Membro
from trabalho import servicos
from trabalho.busca import buscar, numero
from trabalho.models import Card

from . import fabrica


class TextoDaBusca(SimpleTestCase):
    def test_sem_acentos(self):
        self.assertEqual(sem_acentos("Orçamento À VISTA, Čapek"), "orcamento a vista, capek")
        # as macOS writes file names: the accent is a character of its own
        self.assertEqual(sem_acentos("orc\u0327amento"), "orcamento")

    def test_palavras(self):
        self.assertEqual(palavras("  Acme   orçamento "), ["acme", "orcamento"])
        self.assertEqual(palavras(" \u0301 "), [])

    def test_numero(self):
        self.assertEqual([numero(t) for t in ("#12", " 12 ", "12a", "#", "9" * 30)], [12, 12, None, None, None])

    def test_trecho(self):
        texto = "palavra " * 40 + "o orçamento da fachada " + "fim " * 60
        achado = trecho(texto, "ORCAMENTO")
        self.assertIn("orçamento da fachada", achado)
        self.assertTrue(achado.startswith("…") and achado.endswith("…"))
        self.assertLess(len(achado), 150)
        self.assertEqual(trecho("nada aqui", "orçamento"), "")
        self.assertEqual(trecho("curto e com orçamento", "orcamento"), "curto e com orçamento")


class Busca(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org, cls.admin = fabrica.organizacao_com_admin()
        cls.bia = fabrica.membro(cls.org, "bia@example.com", nome="Bia Lima")
        cls.fluxo = fabrica.fluxo(cls.org, cls.admin, "Orçamentos")
        coluna = cls.fluxo.colunas.first()
        cls.card = servicos.criar_card(cls.org, "Fachada da Acme", cls.admin, coluna=coluna, descricao="Orçamento até sexta")
        cls.outro = servicos.criar_card(cls.org, "Cartão de visita", cls.admin, coluna=coluna)
        cls.tarefa = servicos.criar_tarefa(cls.org, "Medir a fachada", cls.admin, card=cls.card)

    def achados(self, usuario, texto, limite=10):
        grupos = buscar(fabrica.membro_de(self.org, usuario), texto, limite)
        return {grupo.codigo: [achado.titulo for achado in grupo.achados] for grupo in grupos if grupo.achados}

    def pagina(self, usuario=None, **filtros):
        self.client.force_login(usuario or self.admin)
        return self.client.get(reverse("trabalho:busca", args=[self.org.slug]), filtros)

    def test_acha_fluxos_cards_e_tarefas_sem_acento(self):
        self.assertEqual(self.achados(self.admin, "orcamento"), {"fluxos": ["Orçamentos"], "cards": ["#1 Fachada da Acme"]})
        self.assertEqual(self.achados(self.admin, "FACHADA"), {"cards": ["#1 Fachada da Acme"], "tarefas": ["Medir a fachada"]})

    def test_todas_as_palavras_em_qualquer_ordem_e_campo(self):
        self.assertEqual(self.achados(self.admin, "acme sexta"), {"cards": ["#1 Fachada da Acme"]})
        self.assertEqual(self.achados(self.admin, "acme sábado"), {})

    def test_o_titulo_vem_antes_e_o_encerrado_depois(self):
        coluna = self.fluxo.colunas.first()
        encerrado = servicos.criar_card(self.org, "Orçamento antigo", self.admin, coluna=coluna)
        servicos.alterar_status(encerrado, Card.Status.FINALIZADO, self.admin)
        servicos.criar_card(self.org, "Orçamento novo", self.admin, coluna=coluna)
        self.assertEqual(
            self.achados(self.admin, "orçamento")["cards"],
            ["#4 Orçamento novo", "#3 Orçamento antigo", "#1 Fachada da Acme"],
        )

    def test_acha_pela_tag(self):
        self.outro.tags.add(servicos.criar_tag(self.org, "Urgência"))
        self.assertEqual(self.achados(self.admin, "urgencia"), {"cards": ["#2 Cartão de visita"]})

    def test_o_numero_acha_o_card_e_com_cerquilha_abre(self):
        self.assertEqual(self.achados(self.admin, "2"), {"cards": ["#2 Cartão de visita"]})
        self.assertRedirects(self.pagina(q="#2"), reverse("trabalho:card", args=[self.org.slug, 2]))
        self.assertContains(self.pagina(q="#99"), "Nada com essas palavras")

    def test_so_o_que_a_pessoa_ve(self):
        privado = fabrica.fluxo(self.org, self.admin, "Fachada secreta", privado=True)
        secreto = servicos.criar_card(self.org, "Fachada em segredo", self.admin, coluna=privado.colunas.first())
        servicos.criar_tarefa(self.org, "Fachada só minha", self.admin, card=self.card, privada=True)
        servicos.criar_tarefa(self.org, "Fachada sem card", self.admin)
        servicos.vincular_card(self.card, privado.colunas.first(), self.admin)
        self.assertEqual(self.achados(self.bia, "fachada"), {"cards": ["#1 Fachada da Acme"], "tarefas": ["Medir a fachada"]})
        self.assertNotContains(self.pagina(self.bia, q="fachada"), "Fachada secreta")
        self.assertContains(self.pagina(self.bia, q=f"#{secreto.numero}"), "Nada com essas palavras")
        convidado = fabrica.membro(self.org, "cliente@example.com", papel=Membro.Papel.CONVIDADO)
        self.assertEqual(self.achados(convidado, "fachada"), {})

    def test_outra_organizacao_fica_de_fora(self):
        outra, dono = fabrica.organizacao_com_admin("Outra", "dono@example.com")
        self.assertEqual(
            [grupo for grupo in buscar(fabrica.membro_de(outra, dono), "fachada", 10) if grupo.achados], []
        )

    def test_curingas_do_banco_sao_letras(self):
        self.assertEqual(self.achados(self.admin, "%"), {})
        self.assertEqual(self.achados(self.admin, "_"), {})

    def test_pagina(self):
        resposta = self.pagina(q="orçamento")
        self.assertContains(resposta, "Busca por “orçamento”")
        self.assertContains(resposta, 'value="orçamento"')
        self.assertContains(resposta, "Orçamento até sexta")
        self.assertContains(self.pagina(), "Escreva no campo de busca")
        self.assertContains(self.pagina(q='"><script>'), "&quot;&gt;&lt;script&gt;")

    def test_mais_de_um_grupo_e_so_dele(self):
        for i in range(9):
            servicos.criar_card(self.org, f"Fachada {i}", self.admin, coluna=self.fluxo.colunas.first())
        resposta = self.pagina(q="fachada")
        self.assertContains(resposta, "Ver os 10")
        self.assertContains(resposta, "Medir a fachada")
        so_cards = self.pagina(q="fachada", em="cards")
        self.assertContains(so_cards, "Fachada 0")
        self.assertNotContains(so_cards, "Medir a fachada")
        self.assertContains(so_cards, "Ver todos os resultados")

    def test_filtros_dos_cards_e_do_quadro_tambem_ignoram_acentos(self):
        self.client.force_login(self.admin)
        lista = self.client.get(reverse("trabalho:cards", args=[self.org.slug]), {"q": "cartao visita"})
        self.assertContains(lista, "Cartão de visita")
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.org.slug, self.fluxo.pk]), {"q": "visita cartao"})
        self.assertContains(quadro, "Cartão de visita")
        self.assertNotContains(quadro, "Fachada da Acme")
