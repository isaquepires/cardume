"""Tags on tasks: the same ones the cards use, on each task's form, in the lists and as a filter of My tasks."""

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from trabalho import servicos
from trabalho.models import Tarefa

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin


class TagsEmTarefasTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        self.urgente = servicos.criar_tag(self.organizacao, "Urgente", "vermelho")
        self.cliente = servicos.criar_tag(self.organizacao, "Do cliente", "verde")
        self.card = servicos.criar_card(
            self.organizacao, "Site", self.ana, coluna=fluxo(self.organizacao, self.ana).colunas.first()
        )
        self.tarefa = servicos.criar_tarefa(self.organizacao, "Ligar", self.ana, card=self.card, responsavel=self.ana)
        self.url = reverse("trabalho:tarefa", args=[self.slug, self.tarefa.pk])
        self.minhas = reverse("trabalho:tarefas", args=[self.slug])
        self.client.force_login(self.ana)

    def desligar(self):
        self.organizacao.recursos_desligados = ["tags_em_tarefas"]
        self.organizacao.save()

    def test_pela_pagina_da_tarefa(self):
        dados = {"titulo": "Ligar", "responsavel": self.ana.pk, "prioridade": 2, "tags": [self.urgente.pk, self.cliente.pk]}
        self.client.post(self.url, dados)
        self.assertEqual(set(self.tarefa.tags.all()), {self.urgente, self.cliente})
        do_card = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertContains(do_card, "alterou tags na tarefa Ligar.")
        self.assertContains(do_card, '<span class="tag tag-vermelho">Urgente</span>')
        # saving again without changing them leaves no trace
        self.client.post(self.url, dados)
        self.assertEqual(self.card.eventos.filter(tipo="tarefa_editada").count(), 1)
        self.client.post(self.url, {**dados, "tags": []})
        self.assertFalse(self.tarefa.tags.exists())

    def test_nova_tarefa_e_filtro_de_minhas_tarefas(self):
        self.client.post(self.minhas, {"titulo": "Pagar", "responsavel": self.ana.pk, "prioridade": 2, "tags": [self.urgente.pk]})
        servicos.criar_tarefa(self.organizacao, "Da Bia", self.bia, responsavel=self.bia, tags=[self.cliente])
        pagina = self.client.get(self.minhas)
        self.assertEqual(list(pagina.context["tags"]), [self.urgente], "only the tags of the person's own open tasks")
        filtrada = self.client.get(self.minhas, {"tag": self.urgente.pk})
        self.assertEqual([tarefa.titulo for _titulo, lista in filtrada.context["grupos"] for tarefa in lista], ["Pagar"])
        servicos.concluir_tarefa(Tarefa.objects.get(titulo="Pagar"), self.ana)
        servicos.editar_tarefa(self.tarefa, self.ana, tags=[self.cliente])
        self.assertContains(self.client.get(self.minhas, {"tag": self.urgente.pk}), "Nada pendente com a tag Urgente.")
        for estranha in ("abc", "999999", ""):
            with self.subTest(tag=estranha):
                self.assertContains(self.client.get(self.minhas, {"tag": estranha}), "Ligar")

    def test_numero_de_consultas_nao_cresce_com_as_tarefas(self):
        def consultas():
            with CaptureQueriesContext(connection) as contexto:
                self.client.get(self.minhas)
            return len(contexto)

        servicos.editar_tarefa(self.tarefa, self.ana, tags=[self.urgente])
        consultas()  # the first visit loads what the next ones find ready
        antes = consultas()
        for n in range(5):
            servicos.criar_tarefa(self.organizacao, f"Tarefa {n}", self.ana, responsavel=self.ana, tags=[self.urgente, self.cliente])
        self.assertEqual(consultas(), antes)

    def test_copia_do_card_e_pagina_das_tags(self):
        servicos.editar_tarefa(self.tarefa, self.ana, tags=[self.urgente])
        copia = servicos.duplicar_card(self.card, membro_de(self.organizacao, self.ana), "Outro site")
        self.assertEqual(list(copia.tarefas.get().tags.all()), [self.urgente])
        self.assertContains(self.client.get(reverse("trabalho:tags", args=[self.slug])), "0 cards, 2 tarefas")
        servicos.apagar_tag(self.urgente, por=self.ana)
        self.assertFalse(self.tarefa.tags.exists())

    def test_desligado(self):
        servicos.editar_tarefa(self.tarefa, self.ana, tags=[self.urgente])
        self.desligar()
        for url in (self.url, self.minhas, reverse("trabalho:card", args=[self.slug, self.card.numero])):
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), '<span class="tag tag-vermelho">')
        self.client.post(self.url, {"titulo": "Ligar já", "responsavel": self.ana.pk, "prioridade": 2, "tags": [self.cliente.pk]})
        self.tarefa.refresh_from_db()
        self.assertEqual((self.tarefa.titulo, list(self.tarefa.tags.all())), ("Ligar já", [self.urgente]))

    def test_so_tags_da_organizacao(self):
        outra, dona = organizacao_com_admin("Outra", "dona@example.com")
        estranha = servicos.criar_tag(outra, "De fora")
        for chamar in (
            lambda: servicos.criar_tarefa(self.organizacao, "Nova", self.ana, tags=[estranha]),
            lambda: servicos.editar_tarefa(self.tarefa, self.ana, tags=[estranha]),
        ):
            with self.assertRaises(ValidationError):
                chamar()
