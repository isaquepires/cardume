"""The time of day a task is due."""

from datetime import datetime, time, timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from trabalho import servicos
from trabalho.models import Tarefa, tarefas_vencidas
from trabalho.tests.fabrica import membro_de, organizacao_com_admin


class HoraNasTarefasTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.card = servicos.criar_card(self.organizacao, "Site da padaria", self.ana)
        self.client.force_login(self.ana)
        # noon, so that there is a before and an after on the same day
        self.agora = timezone.make_aware(datetime.combine(timezone.localdate(), time(12)))
        relogio = patch("django.utils.timezone.now", return_value=self.agora)
        relogio.start()
        self.addCleanup(relogio.stop)
        self.hoje = timezone.localdate()

    def _url(self, nome, *args):
        return reverse(f"trabalho:{nome}", args=[self.organizacao.slug, *args])

    def _tarefa(self, titulo="Ligar", **valores):
        return servicos.criar_tarefa(self.organizacao, titulo, self.ana, responsavel=self.ana, **valores)

    def test_vence_na_hora(self):
        casos = {
            "cedo": (self._tarefa(prazo=self.hoje, hora=time(9)), True),
            "tarde": (self._tarefa(prazo=self.hoje, hora=time(15)), False),
            "o dia todo": (self._tarefa(prazo=self.hoje), False),
            "ontem": (self._tarefa(prazo=self.hoje - timedelta(days=1), hora=time(15)), True),
            "amanhã": (self._tarefa(prazo=self.hoje + timedelta(days=1), hora=time(9)), False),
            "sem prazo": (self._tarefa(), False),
        }
        vencidas = set(Tarefa.objects.filter(tarefas_vencidas()).values_list("pk", flat=True))
        for nome, (tarefa, venceu) in casos.items():
            with self.subTest(nome):
                self.assertEqual(tarefa.venceu, venceu)
                self.assertEqual(tarefa.pk in vencidas, venceu)

    def test_painel_e_lista_separam_pela_hora(self):
        self._tarefa("Cedo", prazo=self.hoje, hora=time(9))
        self._tarefa("Tarde", prazo=self.hoje, hora=time(15))
        self._tarefa("Durante o dia", prazo=self.hoje)
        contexto = self.client.get(self._url("painel")).context
        self.assertEqual([t.titulo for t in contexto["atrasadas"]], ["Cedo"])
        self.assertEqual([t.titulo for t in contexto["de_hoje"]], ["Tarde", "Durante o dia"])
        grupos = [[t.titulo for t in tarefas] for _nome, tarefas in self.client.get(self._url("tarefas")).context["grupos"]]
        self.assertEqual(grupos, [["Cedo"], ["Tarde", "Durante o dia"], [], []])

    def test_a_hora_precisa_do_dia(self):
        with self.assertRaises(ValidationError):
            self._tarefa(hora=time(9))
        tarefa = self._tarefa(prazo=self.hoje, hora=time(15))
        with self.assertRaises(ValidationError):
            servicos.editar_tarefa(tarefa, self.ana, prazo=None, hora=time(9))
        # without the day, the time goes too
        servicos.editar_tarefa(tarefa, self.ana, prazo=None)
        tarefa.refresh_from_db()
        self.assertEqual((tarefa.prazo, tarefa.hora), (None, None))

    def test_criar_e_mudar_pelas_telas(self):
        self.client.post(self._url("nova_tarefa", self.card.numero), {
            "tarefa-titulo": "Reunião", "tarefa-prazo": self.hoje.isoformat(), "tarefa-hora": "15:30", "tarefa-prioridade": 2,
        })
        tarefa = self.card.tarefas.get()
        self.assertEqual(tarefa.hora, time(15, 30))
        self.assertContains(self.client.get(self._url("card", self.card.numero)), "15:30")
        pagina = self.client.get(self._url("tarefa", tarefa.pk))
        self.assertContains(pagina, 'value="15:30"')
        self.client.post(self._url("tarefa", tarefa.pk), {
            "titulo": "Reunião", "prazo": self.hoje.isoformat(), "hora": "", "prioridade": 2,
        })
        tarefa.refresh_from_db()
        self.assertIsNone(tarefa.hora)

    def test_hora_sem_dia_na_pagina_do_card(self):
        resposta = self.client.post(
            self._url("nova_tarefa", self.card.numero),
            {"tarefa-titulo": "Reunião", "tarefa-hora": "15:30", "tarefa-prioridade": 2}, follow=True,
        )
        self.assertContains(resposta, "escolha também o dia")
        self.assertFalse(self.card.tarefas.exists())

    def test_mudar_o_dia_de_varias_mantem_a_hora(self):
        tarefa, amanha = self._tarefa(prazo=self.hoje, hora=time(15)), self.hoje + timedelta(days=1)
        lote = {"tarefas": [tarefa.pk], "acao": "prazo", "prazo": amanha.isoformat()}
        self.client.post(self._url("lote_de_tarefas"), lote)
        tarefa.refresh_from_db()
        self.assertEqual((tarefa.prazo, tarefa.hora), (amanha, time(15)))
        self.client.post(self._url("lote_de_tarefas"), {**lote, "acao": "sem_prazo"})
        tarefa.refresh_from_db()
        self.assertEqual((tarefa.prazo, tarefa.hora), (None, None))

    def test_duplicar_com_e_sem_prazos(self):
        servicos.criar_tarefa(self.organizacao, "Ligar", self.ana, card=self.card, prazo=self.hoje, hora=time(15))
        membro = membro_de(self.organizacao, self.ana)
        com = servicos.duplicar_card(self.card, membro, "Com prazos", prazos=True)
        sem = servicos.duplicar_card(self.card, membro, "Sem prazos")
        self.assertEqual(com.tarefas.get().hora, time(15))
        self.assertIsNone(sem.tarefas.get().hora)

    def test_organizacao_que_nao_usa_hora(self):
        com_hora = self._tarefa(prazo=self.hoje, hora=time(15))
        sem_hora = self._tarefa(prazo=self.hoje)
        self.organizacao.recursos_desligados = ["hora_nas_tarefas"]
        self.organizacao.save()
        self.assertNotContains(self.client.get(self._url("tarefas")), 'type="time"')
        self.assertNotContains(self.client.get(self._url("tarefa", sem_hora.pk)), 'type="time"')
        # one given before still counts, and can be taken out
        self.assertContains(self.client.get(self._url("tarefa", com_hora.pk)), 'value="15:00"')
