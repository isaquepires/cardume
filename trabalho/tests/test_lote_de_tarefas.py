"""Bulk actions on tasks: marking several on My tasks or on a card's page and changing them at once."""

from datetime import date

from django.test import TestCase
from django.urls import reverse

from organizacoes.models import Membro
from trabalho import servicos
from trabalho.models import Tarefa

from .fabrica import fluxo, membro, organizacao_com_admin


class LoteDeTarefasTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        self.gil = membro(self.organizacao, "gil@example.com", papel=Membro.Papel.CONVIDADO, nome="Gil")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.fluxo.membros.add(self.gil)
        self.card = servicos.criar_card(self.organizacao, "Site", self.ana, coluna=self.fluxo.colunas.first())
        self.uma, self.outra = (
            servicos.criar_tarefa(self.organizacao, titulo, self.ana, card=self.card, responsavel=self.ana, prazo=date(2027, 1, 5))
            for titulo in ("Textos", "Fotos")
        )
        self.lote = reverse("trabalho:lote_de_tarefas", args=[self.slug])
        self.minhas = reverse("trabalho:tarefas", args=[self.slug])
        self.pagina = reverse("trabalho:card", args=[self.slug, self.card.numero])
        self.client.force_login(self.ana)

    def mudar(self, acao, *tarefas, **dados):
        tarefas = tarefas or (self.uma, self.outra)
        resposta = self.client.post(self.lote, {"acao": acao, "tarefas": [t.pk for t in tarefas], **dados}, follow=True)
        for tarefa in (self.uma, self.outra):
            if Tarefa.objects.filter(pk=tarefa.pk).exists():
                tarefa.refresh_from_db()
        return resposta

    def test_paginas_entram_e_saem_da_marcacao(self):
        for url in (self.minhas, self.pagina):
            with self.subTest(url=url):
                normal = self.client.get(url)
                self.assertContains(normal, 'href="?lote=1#tarefas"')
                self.assertNotContains(normal, 'class="marcar-tarefa"')
                marcando = self.client.get(url, {"lote": "1"})
                self.assertContains(marcando, 'class="marcar-tarefa"', count=2)
                self.assertContains(marcando, "cardume/lista.")  # collected files have a code in the name
                self.assertContains(marcando, f'href="{url}#tarefas"')
                self.assertNotContains(marcando, 'class="marcar"')
        # the tag chosen in My tasks stays
        urgente = servicos.criar_tag(self.organizacao, "Urgente")
        servicos.editar_tarefa(self.uma, self.ana, tags=[urgente])
        self.assertContains(self.client.get(self.minhas, {"tag": urgente.pk}), f"?tag={urgente.pk}&amp;lote=1#tarefas")

    def test_cada_acao(self):
        voltar = f"{self.pagina}?lote=1"
        resposta = self.mudar("prazo", prazo="2027-02-01", voltar=voltar)
        self.assertRedirects(resposta, voltar)
        self.assertContains(resposta, "2 tarefas alteradas.")
        self.assertEqual({self.uma.prazo, self.outra.prazo}, {date(2027, 2, 1)})
        self.assertEqual(self.card.eventos.filter(tipo="tarefa_editada").count(), 2)
        self.mudar("sem_prazo")
        self.assertEqual({self.uma.prazo, self.outra.prazo}, {None})
        self.mudar("responsavel", responsavel=self.bia.pk)
        self.assertEqual({self.uma.responsavel, self.outra.responsavel}, {self.bia})
        self.mudar("responsavel", responsavel="")
        self.assertIsNone(self.uma.responsavel)
        self.mudar("prioridade", prioridade=4)
        self.assertEqual({self.uma.prioridade, self.outra.prioridade}, {4})
        antiga, nova = (servicos.criar_tag(self.organizacao, nome) for nome in ("Antiga", "Nova"))
        servicos.editar_tarefa(self.uma, self.ana, tags=[antiga])
        self.mudar("por_tag", tag=nova.pk)
        self.assertEqual((set(self.uma.tags.all()), set(self.outra.tags.all())), ({antiga, nova}, {nova}))
        self.assertContains(self.mudar("tirar_tag", tag=antiga.pk), "1 tarefa alterada.")
        self.assertEqual(set(self.uma.tags.all()), {nova})
        self.mudar("concluir")
        self.assertTrue(self.uma.concluida and self.outra.concluida)
        self.assertContains(self.mudar("concluir"), "0 tarefas alteradas.")
        self.mudar("reabrir", self.uma)
        self.assertFalse(self.uma.concluida)
        self.assertContains(self.mudar("apagar"), "2 tarefas apagadas.")
        self.assertFalse(Tarefa.objects.exists())

    def test_nada_marcado_ou_sem_sentido(self):
        self.assertContains(self.client.post(self.lote, {"acao": "concluir"}, follow=True), "Marque pelo menos uma tarefa.")
        for acao, dados in (
            ("voar", {}),
            ("prazo", {}),
            ("prazo", {"prazo": "2027-13-45"}),
            ("prazo", {"prazo": "ontem"}),
            ("prioridade", {"prioridade": "9"}),
        ):
            with self.subTest(acao=acao, dados=dados):
                self.assertContains(self.mudar(acao, **dados), "Escolha o que fazer com as tarefas marcadas.")
        self.assertEqual(self.uma.prazo, date(2027, 1, 5))
        de_fora = membro(organizacao_com_admin("Outra", "dona@example.com")[0], "leo@example.com")
        self.assertEqual(self.client.post(self.lote, {"acao": "responsavel", "tarefas": [self.uma.pk], "responsavel": de_fora.pk}).status_code, 404)

    def test_so_muda_o_que_a_pessoa_pode(self):
        do_gil = servicos.criar_tarefa(self.organizacao, "Do Gil", self.ana, card=self.card, responsavel=self.gil)
        segredo = servicos.criar_tarefa(self.organizacao, "Segredo", self.ana, card=self.card, privada=True)
        self.client.force_login(self.gil)
        self.assertNotContains(self.client.get(self.pagina), "?lote=1", msg_prefix="he manages no tasks on the card")
        resposta = self.mudar("concluir", do_gil, self.uma, segredo)
        self.assertContains(resposta, "1 tarefa alterada.")
        self.assertContains(resposta, "1 tarefa ficou como estava, porque você não pode mudá-la.")
        do_gil.refresh_from_db()
        segredo.refresh_from_db()
        self.assertEqual((do_gil.concluida, self.uma.concluida, segredo.concluida), (True, False, False))
        resposta = self.mudar("apagar", do_gil, self.uma)
        self.assertContains(resposta, "2 tarefas ficaram como estavam")
        self.assertNotContains(resposta, "apagada")

    def test_desligado(self):
        self.organizacao.recursos_desligados = ["tarefas_em_lote"]
        self.organizacao.save()
        self.assertEqual(self.client.post(self.lote, {"acao": "concluir", "tarefas": [self.uma.pk]}).status_code, 404)
        for url in (self.minhas, self.pagina):
            pagina = self.client.get(url, {"lote": "1"})
            self.assertNotContains(pagina, "marcar-tarefa")
            self.assertNotContains(pagina, "lote=1#tarefas")
        self.organizacao.recursos_desligados = ["tags_em_tarefas"]
        self.organizacao.save()
        tag = servicos.criar_tag(self.organizacao, "Urgente")
        self.assertNotContains(self.client.get(self.minhas, {"lote": "1"}), "por_tag")
        self.assertContains(self.mudar("por_tag", tag=tag.pk), "Escolha o que fazer")
