"""Delivery milestones: tasks of a card that stand out on its page."""

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from trabalho import servicos
from trabalho.models import Tarefa

from .fabrica import fluxo, membro_de, organizacao_com_admin


class MarcosTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        coluna = fluxo(self.organizacao, self.ana).colunas.first()
        self.card = servicos.criar_card(self.organizacao, "Site", self.ana, coluna=coluna)
        self.pagina = reverse("trabalho:card", args=[self.slug, self.card.numero])
        self.nova = reverse("trabalho:nova_tarefa", args=[self.slug, self.card.numero])
        self.client.force_login(self.ana)

    def desligar(self):
        self.organizacao.recursos_desligados = ["marcos"]
        self.organizacao.save()

    def test_criar_e_mudar_pela_pagina(self):
        self.assertNotContains(self.client.get(self.pagina), "card-marcos")
        self.client.post(self.nova, {"tarefa-titulo": "Layout aprovado", "tarefa-prioridade": 2, "tarefa-marco": "on"})
        tarefa = Tarefa.objects.get()
        self.assertTrue(tarefa.marco)
        pagina = self.client.get(self.pagina)
        self.assertEqual(pagina.context["marcos"], [tarefa])
        self.assertContains(pagina, "card-marcos")
        servicos.concluir_tarefa(tarefa, self.ana)
        self.assertContains(self.client.get(self.pagina), "entregue")
        url = reverse("trabalho:tarefa", args=[self.slug, tarefa.pk])
        self.assertContains(self.client.get(url), '<span class="marco">Marco de entrega</span>')
        self.client.post(url, {"titulo": tarefa.titulo, "prioridade": 2})
        tarefa.refresh_from_db()
        self.assertFalse(tarefa.marco)
        self.assertContains(self.client.get(self.pagina), "alterou marco de entrega na tarefa Layout aprovado.")

    def test_so_as_tarefas_de_um_card(self):
        solta = servicos.criar_tarefa(self.organizacao, "Pagar", self.ana, responsavel=self.ana)
        url = reverse("trabalho:tarefa", args=[self.slug, solta.pk])
        self.assertNotContains(self.client.get(url), 'name="marco"')

    def test_vai_para_a_copia_do_card(self):
        servicos.criar_tarefa(
            self.organizacao, "Entrega", self.ana, card=self.card, marco=True, prazo=timezone.localdate() + timedelta(days=3)
        )
        copia = servicos.duplicar_card(self.card, membro_de(self.organizacao, self.ana), "Outro site")
        self.assertEqual((copia.tarefas.get().marco, copia.tarefas.get().prazo), (True, None))

    def test_desligado(self):
        marco = servicos.criar_tarefa(self.organizacao, "Entrega", self.ana, card=self.card, marco=True)
        self.desligar()
        pagina = self.client.get(self.pagina)
        self.assertNotContains(pagina, 'class="marco"')
        self.assertNotContains(pagina, 'name="tarefa-marco"')
        self.client.post(self.nova, {"tarefa-titulo": "Outra", "tarefa-prioridade": 2, "tarefa-marco": "on"})
        self.assertFalse(Tarefa.objects.get(titulo="Outra").marco)
        # saving it with the feature off leaves the mark as it was
        self.client.post(reverse("trabalho:tarefa", args=[self.slug, marco.pk]), {"titulo": "Entrega final", "prioridade": 2})
        marco.refresh_from_db()
        self.assertEqual((marco.titulo, marco.marco), ("Entrega final", True))
