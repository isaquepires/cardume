"""Core features an organization turns off: hidden from its screens, refused by its pages, kept as they were."""

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from organizacoes import servicos as organizacoes
from organizacoes.recursos import CODIGOS
from trabalho import servicos
from trabalho.models import Card, GrupoDeTarefas, Tarefa

from .fabrica import fluxo, organizacao_com_admin


class RecursosTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.quadro = fluxo(self.organizacao, self.ana)
        self.outro = fluxo(self.organizacao, self.ana, nome="Produção")
        self.card = servicos.criar_card(self.organizacao, "Site", self.ana, coluna=self.quadro.colunas.first())
        self.pagina = reverse("trabalho:card", args=[self.slug, self.card.numero])
        self.client.force_login(self.ana)

    def desligar(self, *codigos):
        organizacoes.escolher_recursos(self.organizacao, [codigo for codigo in CODIGOS if codigo not in codigos], por=self.ana)
        self.organizacao.refresh_from_db()

    def test_servico_e_configuracoes(self):
        self.assertTrue(all(self.organizacao.recursos.values()))
        with self.assertRaisesMessage(ValidationError, "Recurso desconhecido: voar."):
            organizacoes.escolher_recursos(self.organizacao, ["voar"])
        configuracoes = reverse("configuracoes", args=[self.slug])
        self.assertContains(self.client.get(configuracoes), "Grupos de tarefas")
        ligados = [codigo for codigo in CODIGOS if codigo != "grupos_de_tarefas"]
        resposta = self.client.post(configuracoes, {"secao": "recursos", "recursos": ligados}, follow=True)
        self.assertContains(resposta, "Recursos salvos.")
        self.organizacao.refresh_from_db()
        self.assertEqual(self.organizacao.recursos_desligados, ["grupos_de_tarefas"])
        self.client.post(configuracoes, {"secao": "recursos", "recursos": ligados})
        self.assertEqual(self.organizacao.auditoria.filter(acao="recursos_alterados").count(), 1)
        auditoria = self.client.get(reverse("auditoria", args=[self.slug]))
        self.assertContains(auditoria, "Desligou: Grupos de tarefas")
        self.client.post(configuracoes, {"secao": "recursos", "recursos": CODIGOS})
        self.assertContains(self.client.get(reverse("auditoria", args=[self.slug])), "Ligou: Grupos de tarefas")

    def test_lista(self):
        self.desligar("lista")
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.quadro.pk]))
        self.assertNotContains(quadro, reverse("trabalho:lista", args=[self.slug, self.quadro.pk]))
        self.assertEqual(self.client.get(reverse("trabalho:lista", args=[self.slug, self.quadro.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("trabalho:lote", args=[self.slug, self.quadro.pk])).status_code, 404)

    def test_varios_fluxos(self):
        self.assertContains(self.client.get(self.pagina), reverse("trabalho:vincular", args=[self.slug, self.card.numero]))
        self.desligar("varios_fluxos")
        self.assertNotContains(self.client.get(self.pagina), reverse("trabalho:vincular", args=[self.slug, self.card.numero]))
        resposta = self.client.post(reverse("trabalho:vincular", args=[self.slug, self.card.numero]), {"fluxo": self.outro.pk})
        self.assertEqual(resposta.status_code, 404)

    def test_cards_filhos(self):
        self.desligar("cards_filhos")
        self.assertNotContains(self.client.get(self.pagina), "Cards filhos")
        novo_filho = reverse("trabalho:novo_filho", args=[self.slug, self.card.numero])
        self.assertEqual(self.client.post(novo_filho, {"titulo": "Contato"}).status_code, 404)
        # children made before still show, without a way to add more
        servicos.criar_card(self.organizacao, "Contato", self.ana, card_pai=self.card)
        pagina = self.client.get(self.pagina)
        self.assertContains(pagina, "Cards filhos")
        self.assertNotContains(pagina, novo_filho)

    def test_grupos_de_tarefas(self):
        grupo = servicos.criar_grupo_de_tarefas(self.card, "Briefing")
        servicos.criar_tarefa(self.organizacao, "Reunião", self.ana, card=self.card, grupo=grupo)
        self.desligar("grupos_de_tarefas")
        pagina = self.client.get(self.pagina)
        self.assertEqual([tarefa.titulo for tarefa in pagina.context["tarefas_sem_grupo"]], ["Reunião"])
        self.assertEqual(pagina.context["grupos"], [])
        self.assertNotContains(pagina, "Criar um grupo de tarefas")
        self.assertEqual(self.client.post(reverse("trabalho:novo_grupo", args=[self.slug, self.card.numero]), {"nome": "X"}).status_code, 404)
        self.assertEqual(self.client.post(reverse("trabalho:grupo", args=[self.slug, grupo.pk]), {"acao": "apagar"}).status_code, 404)
        nova = reverse("trabalho:nova_tarefa", args=[self.slug, self.card.numero])
        self.client.post(nova, {"tarefa-titulo": "Pauta", "tarefa-prioridade": 2, "tarefa-grupo": grupo.pk})
        self.assertIsNone(Tarefa.objects.get(titulo="Pauta").grupo)
        self.assertTrue(GrupoDeTarefas.objects.filter(pk=grupo.pk).exists(), "the group stays")

    def test_tarefas_privadas_e_cards_secretos(self):
        servicos.editar_card(self.card, self.ana, secreto=True)
        self.desligar("tarefas_privadas", "cards_secretos")
        pagina = self.client.get(self.pagina)
        self.assertNotIn("secreto", pagina.context["form"].fields)
        self.assertNotContains(pagina, 'name="tarefa-privada"')
        self.client.post(reverse("trabalho:nova_tarefa", args=[self.slug, self.card.numero]),
                         {"tarefa-titulo": "Senha", "tarefa-prioridade": 2, "tarefa-privada": "on"})
        self.assertFalse(Tarefa.objects.get(titulo="Senha").privada)
        self.client.post(reverse("trabalho:editar_card", args=[self.slug, self.card.numero]), {"titulo": "Site novo"})
        card = Card.objects.get(pk=self.card.pk)
        self.assertEqual((card.titulo, card.secreto), ("Site novo", True), "a secret card stays secret")
