"""My tasks, one page at a time."""

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from trabalho import servicos
from trabalho.tests.fabrica import organizacao_com_admin


@patch("trabalho.views.TAREFAS_POR_PAGINA", 3)
class PaginasDeTarefasTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.client.force_login(self.ana)
        self.url = reverse("trabalho:tarefas", args=[self.organizacao.slug])

    def _tarefa(self, titulo, dias=None, **outros):
        prazo = None if dias is None else timezone.localdate() + timedelta(days=dias)
        return servicos.criar_tarefa(self.organizacao, titulo, self.ana, responsavel=self.ana, prazo=prazo, **outros)

    def _titulos(self, resposta):
        return [(str(grupo), [t.titulo for t in lista]) for grupo, lista in resposta.context["grupos"] if lista]

    def test_segue_a_ordem_dos_grupos(self):
        self._tarefa("Sem dia")
        self._tarefa("Semana que vem", 7)
        self._tarefa("De hoje", 0)
        self._tarefa("Bem atrasada", -5)
        self._tarefa("Atrasada", -1)
        primeira = self.client.get(self.url)
        self.assertEqual(self._titulos(primeira), [("Atrasadas", ["Bem atrasada", "Atrasada"]), ("Hoje", ["De hoje"])])
        self.assertContains(primeira, 'href="?pagina=2"')
        segunda = self.client.get(self.url, {"pagina": 2})
        self.assertEqual(self._titulos(segunda), [("Próximos dias", ["Semana que vem"]), ("Sem prazo", ["Sem dia"])])

    def test_uma_pagina_so_nao_tem_links(self):
        self._tarefa("Única")
        self.assertNotContains(self.client.get(self.url), "paginacao")

    def test_a_tag_escolhida_segue_nas_paginas(self):
        tag = servicos.criar_tag(self.organizacao, "Site", "azul")
        for i in range(4):
            self._tarefa(f"Tarefa {i}", tags=[tag])
        self.assertContains(self.client.get(self.url, {"tag": tag.pk}), f'href="?tag={tag.pk}&pagina=2"')

    def test_as_concluidas_ficam_na_primeira_e_tem_limite(self):
        for i in range(4):
            servicos.concluir_tarefa(self._tarefa(f"Feita {i}"), self.ana)
            self._tarefa(f"Aberta {i}")
        primeira = self.client.get(self.url)
        self.assertEqual(len(primeira.context["concluidas"]), 3)
        self.assertContains(primeira, "Só as 3 mais recentes.")
        self.assertEqual(self.client.get(self.url, {"pagina": 2}).context["concluidas"], [])
