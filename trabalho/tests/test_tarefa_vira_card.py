"""Turning a task into a card: what goes along, who sees the card, and who may do it."""

from datetime import date
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho import servicos, sinais
from trabalho.models import Card, Evento, Tarefa

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin


class TarefaViraCardTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        self.caio = membro(self.organizacao, "caio@example.com", nome="Caio")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.entrada, self.proposta, _fechado = self.fluxo.colunas.all()
        self.card = servicos.criar_card(self.organizacao, "Site", self.ana, coluna=self.proposta)
        self.tarefa = servicos.criar_tarefa(
            self.organizacao,
            "Blog do site",
            self.ana,
            card=self.card,
            responsavel=self.bia,
            prazo=date(2027, 2, 10),
            descricao="Com três textos.",
        )

    def endereco(self, nome, tarefa=None):
        return reverse(f"trabalho:{nome}", args=[self.slug, (tarefa or self.tarefa).pk])

    def transformar(self, tarefa=None, quem=None, **opcoes):
        return servicos.transformar_em_card(tarefa or self.tarefa, membro_de(self.organizacao, quem or self.ana), **opcoes)

    def test_pela_pagina_da_tarefa(self):
        urgente = servicos.criar_tag(self.organizacao, "Urgente")
        servicos.editar_tarefa(self.tarefa, self.ana, tags=[urgente])
        self.client.force_login(self.bia)
        pagina = self.client.get(self.endereco("tarefa"))
        self.assertContains(pagina, "Transformar em card")
        form = pagina.context["form_virar_card"]
        self.assertEqual(form.fields["coluna"].initial, self.entrada.pk, "the first column of the flow its card is in")
        self.assertContains(pagina, f"Deixar como card filho do #{self.card.numero}")
        dados = {"virar-coluna": self.entrada.pk, "virar-filho": "on"}
        resposta = self.client.post(self.endereco("transformar_em_card"), dados, follow=True)
        novo = Card.objects.exclude(pk=self.card.pk).get()
        self.assertRedirects(resposta, reverse("trabalho:card", args=[self.slug, novo.numero]))
        self.assertContains(resposta, f"A tarefa virou o card #{novo.numero}.")
        self.assertContains(resposta, "criou o card a partir de uma tarefa.")
        self.assertEqual(
            (novo.titulo, novo.descricao, novo.lider, novo.prazo, novo.card_pai, novo.secreto),
            ("Blog do site", "Com três textos.", self.bia, date(2027, 2, 10), self.card, False),
        )
        self.assertEqual((novo.vinculos.get().coluna, list(novo.tags.all())), (self.entrada, [urgente]))
        self.assertFalse(Tarefa.objects.exists())
        antigo = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertContains(antigo, f"transformou a tarefa Blog do site no card #{novo.numero}.")
        self.assertFalse(self.card.eventos.filter(tipo__in=[Evento.Tipo.CARD_FILHO, Evento.Tipo.TAREFA_APAGADA]).exists())

    def test_sem_fluxo_e_sem_card_pai(self):
        self.client.force_login(self.ana)
        self.client.post(self.endereco("transformar_em_card"), {"virar-coluna": ""})
        novo = Card.objects.exclude(pk=self.card.pk).get()
        self.assertEqual((novo.card_pai, novo.vinculos.count()), (None, 0))

    def test_tarefa_solta(self):
        solta = servicos.criar_tarefa(self.organizacao, "Festa", self.bia, responsavel=self.bia)
        self.client.force_login(self.bia)
        pagina = self.client.get(self.endereco("tarefa", solta))
        self.assertNotContains(pagina, "card filho")
        self.client.post(self.endereco("transformar_em_card", solta), {"virar-coluna": self.proposta.pk})
        self.assertEqual(Card.objects.get(titulo="Festa").vinculos.get().coluna, self.proposta)

    def test_tarefa_privada_vira_card_secreto_sem_deixar_rastro(self):
        privada = servicos.criar_tarefa(
            self.organizacao, "Desconto", self.bia, card=self.card, responsavel=self.ana, privada=True
        )
        antes = self.card.eventos.count()
        novo = self.transformar(privada, coluna=self.entrada)
        self.assertEqual((novo.secreto, novo.lider, list(novo.equipe.all())), (True, self.ana, [self.bia]))
        self.assertEqual(self.card.eventos.count(), antes)
        visiveis = Card.objects.visiveis_para(membro_de(self.organizacao, self.caio))
        self.assertNotIn(novo, visiveis)
        self.assertIn(novo, Card.objects.visiveis_para(membro_de(self.organizacao, self.bia)))

    def test_tarefa_de_card_secreto_leva_quem_ja_via(self):
        servicos.editar_card(self.card, self.ana, secreto=True, lider=self.bia, equipe=[self.caio])
        self.client.force_login(self.bia)
        self.assertContains(self.client.get(self.endereco("tarefa")), "O card será secreto")
        novo = self.transformar(quem=self.bia, coluna=self.entrada)
        self.assertEqual((novo.secreto, novo.lider, set(novo.equipe.all())), (True, self.bia, {self.ana, self.caio}))

    def test_sem_cards_secretos_a_tarefa_restrita_nao_vira_card(self):
        privada = servicos.criar_tarefa(self.organizacao, "Desconto", self.ana, card=self.card, privada=True)
        self.organizacao.recursos_desligados = ["cards_secretos"]
        self.organizacao.save()
        self.client.force_login(self.ana)
        resposta = self.client.post(self.endereco("transformar_em_card", privada), {"virar-coluna": ""}, follow=True)
        self.assertRedirects(resposta, self.endereco("tarefa", privada))
        self.assertContains(resposta, "a organização desligou os cards secretos")
        self.assertTrue(Tarefa.objects.filter(pk=privada.pk).exists())
        self.assertEqual(Card.objects.count(), 1)

    def test_responsavel_que_saiu_nao_vira_lider(self):
        Membro.objects.get(usuario=self.bia).delete()
        self.tarefa.refresh_from_db()
        self.assertIsNone(self.transformar().lider)

    def test_tarefa_concluida_fica_como_esta(self):
        servicos.concluir_tarefa(self.tarefa, self.bia)
        self.client.force_login(self.ana)
        self.assertNotContains(self.client.get(self.endereco("tarefa")), "Transformar em card")
        self.assertEqual(self.client.post(self.endereco("transformar_em_card")).status_code, 403)
        with self.assertRaises(ValidationError):
            self.transformar()

    def test_quem_nao_pode(self):
        gil = membro(self.organizacao, "gil@example.com", papel=Membro.Papel.CONVIDADO, nome="Gil")
        self.fluxo.membros.add(gil)
        dele = servicos.criar_tarefa(self.organizacao, "Minha", gil, responsavel=gil)
        self.client.force_login(gil)
        self.assertNotContains(self.client.get(self.endereco("tarefa", dele)), "Transformar em card")
        self.assertEqual(self.client.post(self.endereco("transformar_em_card", dele)).status_code, 403)
        # without seeing the task, not even that it exists
        self.client.force_login(self.caio)
        self.assertEqual(self.client.post(self.endereco("transformar_em_card", dele)).status_code, 404)

    def test_coluna_de_fluxo_que_nao_ve(self):
        reservado = fluxo(self.organizacao, self.ana, nome="Diretoria", privado=True)
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(self.endereco("tarefa")), "Diretoria")
        dados = {"virar-coluna": reservado.colunas.first().pk}
        resposta = self.client.post(self.endereco("transformar_em_card"), dados, follow=True)
        self.assertContains(resposta, "Escolha uma coluna da lista.")
        self.assertTrue(Tarefa.objects.filter(pk=self.tarefa.pk).exists())

    def test_recurso_desligado(self):
        organizacoes.escolher_recursos(self.organizacao, ["cards_filhos"], por=self.ana)
        self.client.force_login(self.ana)
        self.assertNotContains(self.client.get(self.endereco("tarefa")), "Transformar em card")
        self.assertEqual(self.client.post(self.endereco("transformar_em_card")).status_code, 404)

    def test_sinais(self):
        ouvidos = mock.Mock()
        for sinal in (sinais.card_criado, sinais.tarefa_apagada):
            sinal.connect(ouvidos, weak=False)
            self.addCleanup(sinal.disconnect, ouvidos)
        pk = self.tarefa.pk
        with self.captureOnCommitCallbacks(execute=True):
            novo = self.transformar()
        criado, apagada = (chamada.kwargs for chamada in ouvidos.call_args_list)
        self.assertEqual((criado["card"], apagada["tarefa"].pk), (novo, pk))
