"""Groups of tasks on the card page."""

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from organizacoes import servicos as organizacoes
from trabalho import servicos
from trabalho.models import GrupoDeTarefas, Tarefa

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin


class GruposTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.quadro = fluxo(self.organizacao, self.ana)
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=self.quadro.colunas.first())
        self.pagina = reverse("trabalho:card", args=[self.slug, self.card.numero])
        self.client.force_login(self.ana)

    def test_servicos(self):
        briefing = servicos.criar_grupo_de_tarefas(self.card, "  Briefing ")
        self.assertEqual(str(briefing), "Briefing")
        tarefa = servicos.criar_tarefa(self.organizacao, "Reunião", self.ana, card=self.card, grupo=briefing)
        self.assertEqual(tarefa.grupo, briefing)
        outro = servicos.criar_card(self.organizacao, "Outro", self.ana)
        with self.assertRaisesMessage(ValidationError, "O grupo é de outro card."):
            servicos.criar_tarefa(self.organizacao, "Errada", self.ana, card=outro, grupo=briefing)
        with self.assertRaisesMessage(ValidationError, "O grupo é de outro card."):
            servicos.criar_tarefa(self.organizacao, "Solta", self.ana, grupo=briefing)
        with self.assertRaisesMessage(ValidationError, "O grupo precisa de um nome."):
            servicos.criar_grupo_de_tarefas(self.card, " ")
        with self.assertRaisesMessage(ValidationError, "O grupo precisa de um nome."):
            servicos.renomear_grupo_de_tarefas(briefing, "")
        servicos.renomear_grupo_de_tarefas(briefing, "Começo")
        self.assertEqual(GrupoDeTarefas.objects.get().nome, "Começo")
        servicos.apagar_grupo_de_tarefas(briefing)
        tarefa.refresh_from_db()
        self.assertIsNone(tarefa.grupo)

    def test_pela_pagina_do_card(self):
        self.assertContains(self.client.get(self.pagina), "Nenhuma tarefa neste card.")
        self.client.post(reverse("trabalho:novo_grupo", args=[self.slug, self.card.numero]), {"nome": "Briefing"})
        grupo = GrupoDeTarefas.objects.get()
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, "Nenhuma tarefa neste grupo.")
        self.assertNotContains(pagina, "Nenhuma tarefa neste card.")
        self.assertEqual(list(pagina.context["form_tarefa"].fields["grupo"].queryset), [grupo])

        nova = reverse("trabalho:nova_tarefa", args=[self.slug, self.card.numero])
        self.client.post(nova, {"tarefa-titulo": "Reunião", "tarefa-prioridade": 2, "tarefa-grupo": grupo.pk})
        self.client.post(nova, {"tarefa-titulo": "Pauta", "tarefa-prioridade": 2, "tarefa-grupo": grupo.pk})
        self.client.post(nova, {"tarefa-titulo": "Solta", "tarefa-prioridade": 2})
        servicos.concluir_tarefa(Tarefa.objects.get(titulo="Reunião"), self.ana)
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, "1 de 2")
        self.assertEqual([tarefa.titulo for tarefa in pagina.context["tarefas_sem_grupo"]], ["Solta"])

        # a group of another card is refused by the form
        outro = servicos.criar_card(self.organizacao, "Outro", self.ana)
        de_outro = servicos.criar_grupo_de_tarefas(outro, "Alheio")
        self.client.post(nova, {"tarefa-titulo": "Errada", "tarefa-prioridade": 2, "tarefa-grupo": de_outro.pk})
        self.assertFalse(Tarefa.objects.filter(titulo="Errada").exists())

        url = reverse("trabalho:grupo", args=[self.slug, grupo.pk])
        self.assertRedirects(self.client.post(url, {"nome": "Começo"}), self.pagina)
        self.assertContains(self.client.get(self.pagina), "Começo")
        resposta = self.client.post(url, {"nome": " "}, follow=True)
        self.assertContains(resposta, "O grupo precisa de um nome.")
        resposta = self.client.post(url, {"acao": "apagar"}, follow=True)
        self.assertContains(resposta, "Grupo Começo apagado. As tarefas dele ficaram no card.")
        self.assertEqual(Tarefa.objects.filter(card=self.card, grupo__isnull=True).count(), 3)
        resposta = self.client.post(reverse("trabalho:novo_grupo", args=[self.slug, self.card.numero]), {"nome": ""}, follow=True)
        self.assertContains(resposta, "O grupo precisa de um nome.")

    def test_quem_pode(self):
        grupo = servicos.criar_grupo_de_tarefas(self.card, "Briefing")
        bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        organizacoes.alterar_papel(membro_de(self.organizacao, bia), f"perfil:{perfil.pk}")
        self.client.force_login(bia)
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, "Briefing")
        self.assertNotContains(pagina, "Renomear ou apagar o grupo")
        self.assertNotContains(pagina, "Criar um grupo de tarefas")
        self.assertEqual(self.client.post(reverse("trabalho:grupo", args=[self.slug, grupo.pk]), {"acao": "apagar"}).status_code, 403)
        novo = reverse("trabalho:novo_grupo", args=[self.slug, self.card.numero])
        self.assertEqual(self.client.post(novo, {"nome": "Outro"}).status_code, 403)
