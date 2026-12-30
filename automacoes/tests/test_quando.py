"""When a rule runs: at a given task's completion, and with waits counted in working time only."""

from datetime import datetime, time, timedelta
from unittest import mock

from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from automacoes import horario, motor, servicos
from automacoes.models import Automacao, Execucao, HorarioDeTrabalho
from trabalho import servicos as trabalho
from trabalho.models import Vinculo

from .test_automacoes import Base

Gatilho, Estado, Contagem = Automacao.Gatilho, Execucao.Estado, Automacao.Contagem


class UmaTarefaTestes(Base):
    def concluir(self, card, titulo, **opcoes):
        tarefa = trabalho.criar_tarefa(self.organizacao, titulo, self.ana, card=card, **opcoes)
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.concluir_tarefa(tarefa, self.ana)

    def test_so_a_tarefa_pedida(self):
        self.regra(self.entrada, Gatilho.TAREFA_CONCLUIDA, condicoes={"tarefa": "Enviar proposta"}, mover_para=self.proposta.pk)
        card = self.card()
        trabalho.criar_tarefa(self.organizacao, "Ainda aberta", self.ana, card=card)
        self.concluir(card, "Outra coisa")
        self.concluir(card, "Enviar proposta", privada=True)
        self.assertFalse(Execucao.objects.exists())
        self.concluir(card, "enviar PROPOSTA ")
        self.assertEqual(Vinculo.objects.get(card=card).coluna, self.proposta)
        self.concluir(card, "Enviar proposta")
        self.assertEqual(Execucao.objects.count(), 1, "the card is no longer in the column")

    def test_sem_dizer_qual_vale_qualquer_uma(self):
        self.regra(self.entrada, Gatilho.TAREFA_CONCLUIDA, adicionar_tag=self.vip.pk)
        card = self.card()
        self.concluir(card, "Segredo", privada=True)
        self.assertFalse(Execucao.objects.exists())
        self.concluir(card, "Qualquer")
        self.concluir(card, "Outra")
        self.assertEqual(Execucao.objects.count(), 2)

    def test_pagina_lista_e_modelo(self):
        self.client.force_login(self.ana)
        nova = reverse("automacoes:nova", args=[self.slug, self.comercial.pk])
        dados = {
            "nome": "Andar", "coluna": self.entrada.pk, "gatilho": "tarefa_concluida", "qual_tarefa": " Aprovar ", "atraso": 0,
            "unidade": "minutos", "mover_para": self.proposta.pk, "ativa": "on",
        }
        self.client.post(nova, dados)
        regra = Automacao.objects.get()
        self.assertEqual(regra.condicoes, {"tarefa": "Aprovar"})
        lista = self.client.get(reverse("automacoes:fluxo", args=[self.slug, self.comercial.pk]))
        self.assertContains(lista, "Quando a tarefa “Aprovar” de um card da coluna é concluída, na hora:")
        pagina = reverse("automacoes:automacao", args=[self.slug, regra.pk])
        self.assertContains(self.client.get(pagina), 'value="Aprovar"')
        outro = trabalho.criar_fluxo(self.organizacao, "Outro", self.ana)
        servicos.importar_fluxo(outro, servicos.exportar_fluxo(self.comercial))
        copia = Automacao.objects.get(coluna__fluxo=outro)
        self.assertEqual((copia.gatilho, copia.condicoes, copia.contagem), ("tarefa_concluida", {"tarefa": "Aprovar"}, "corrida"))
        # with another trigger, the task it named goes away
        self.client.post(pagina, {**dados, "gatilho": "saiu"})
        regra.refresh_from_db()
        self.assertEqual(regra.condicoes, {})


class ContaTestes(SimpleTestCase):
    """2027-01-04 is a Monday."""

    COMERCIAL = HorarioDeTrabalho(dias=[0, 1, 2, 3, 4], inicio=time(9), fim=time(18))
    PLANTAO = HorarioDeTrabalho(dias=[1, 5], inicio=time(8), fim=time(12))

    def quando(self, agora, minutos, contagem, dados):
        regra = Automacao(atraso_em_minutos=minutos, contagem=contagem)
        with mock.patch("automacoes.horario.da_organizacao", return_value=dados), mock.patch.object(Automacao, "organizacao", None):
            quando = horario.executar_em(regra, timezone.make_aware(datetime.fromisoformat(agora)))
        return timezone.make_naive(quando).isoformat(" ", "minutes")

    def test_contas(self):
        horas, dias = Contagem.HORAS_UTEIS, Contagem.DIAS_UTEIS
        for agora, minutos, contagem, dados, esperado in [
            ("2027-01-08 17:00", 120, Contagem.CORRIDA, self.COMERCIAL, "2027-01-08 19:00"),
            ("2027-01-04 10:00", 120, horas, self.COMERCIAL, "2027-01-04 12:00"),
            ("2027-01-08 17:00", 120, horas, self.COMERCIAL, "2027-01-11 10:00"),
            ("2027-01-04 09:00", 9 * 60, horas, self.COMERCIAL, "2027-01-04 18:00"),
            ("2027-01-04 09:00", 9 * 60 + 1, horas, self.COMERCIAL, "2027-01-05 09:01"),
            ("2027-01-04 09:00", 45 * 60, horas, self.COMERCIAL, "2027-01-08 18:00"),
            ("2027-01-06 14:00", 90 * 60, horas, self.COMERCIAL, "2027-01-20 14:00"),
            ("2027-01-09 11:00", 0, horas, self.COMERCIAL, "2027-01-11 09:00"),
            ("2027-01-04 18:00", 0, horas, self.COMERCIAL, "2027-01-05 09:00"),
            ("2027-01-04 07:00", 0, horas, self.COMERCIAL, "2027-01-04 09:00"),
            ("2027-01-04 15:00", 0, horas, self.COMERCIAL, "2027-01-04 15:00"),
            ("2027-01-08 15:00", 1440, dias, self.COMERCIAL, "2027-01-11 15:00"),
            ("2027-01-08 20:00", 1440, dias, self.COMERCIAL, "2027-01-12 09:00"),
            ("2027-01-06 15:00", 1440 * 12, dias, self.COMERCIAL, "2027-01-22 15:00"),
            ("2027-01-04 10:00", 5 * 60, horas, self.PLANTAO, "2027-01-09 09:00"),
            ("2027-01-05 10:00", 1440 * 3, dias, self.PLANTAO, "2027-01-16 10:00"),
        ]:
            with self.subTest(agora=agora, minutos=minutos, contagem=contagem):
                self.assertEqual(self.quando(agora, minutos, contagem, dados), esperado)

    def test_a_maior_espera_que_o_formulario_aceita_e_rapida(self):
        curto = HorarioDeTrabalho(dias=[6], inicio=time(9), fim=time(10))
        for contagem in (Contagem.HORAS_UTEIS, Contagem.DIAS_UTEIS):
            self.assertGreater(self.quando("2027-01-04 10:00", 100000 * 60, contagem, curto), "2027-01-04")


class HorarioDeTrabalhoTestes(Base):
    def test_fora_do_horario_espera_o_trabalhador(self):
        self.regra(self.proposta, adicionar_tag=self.vip.pk, contagem=Contagem.HORAS_UTEIS)
        card, sabado = self.card(), timezone.make_aware(datetime(2027, 1, 9, 11))
        with mock.patch("automacoes.motor.timezone.now", return_value=sabado):
            self.mover(card, self.proposta)
        execucao = self.ultima()
        self.assertEqual((execucao.estado, timezone.localtime(execucao.executar_em)), (Estado.AGENDADA, timezone.make_aware(datetime(2027, 1, 11, 9))))
        self.mover(card, self.entrada)
        with mock.patch("automacoes.motor.timezone.now", return_value=sabado + timedelta(days=2)):
            self.mover(card, self.proposta)
        self.assertEqual((self.ultima().estado, motor.textos(self.ultima())), (Estado.FEITA, ["Pôs a tag VIP."]))

    def test_pagina_do_horario(self):
        self.client.force_login(self.ana)
        url = reverse("automacoes:horario", args=[self.slug])
        self.assertContains(self.client.get(url), 'value="09:00"')
        configuracoes = reverse("configuracoes", args=[self.slug])
        self.assertContains(self.client.get(configuracoes), "de segunda-feira a sexta-feira, das 09:00 às 18:00")
        self.assertContains(self.client.post(url, {"dias": ["1"], "inicio": "10:00", "fim": "10:30"}), "pelo menos uma hora depois do começo")
        self.assertContains(self.client.post(url, {"inicio": "10:00", "fim": "12:00"}), "Este campo é obrigatório.")
        self.assertRedirects(self.client.post(url, {"dias": ["5", "1"], "inicio": "08:00", "fim": "12:00"}), url)
        salvo = HorarioDeTrabalho.objects.get(organizacao=self.organizacao)
        self.assertEqual((salvo.dias, salvo.inicio, salvo.fim), ([5, 1], time(8), time(12)))
        nova = self.client.get(reverse("automacoes:nova", args=[self.slug, self.comercial.pk]))
        self.assertContains(nova, "terça-feira e sábado, das 08:00 às 12:00")
        self.assertEqual(self.organizacao.auditoria.first().acao, "horario_de_trabalho")
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_a_regra_guarda_como_contar(self):
        self.client.force_login(self.ana)
        nova = reverse("automacoes:nova", args=[self.slug, self.comercial.pk])
        base = {"nome": "Lembrar", "coluna": self.entrada.pk, "gatilho": "entrou", "status": "finalizado", "ativa": "on", "so_no_horario": "on"}
        lista = reverse("automacoes:fluxo", args=[self.slug, self.comercial.pk])
        for atraso, unidade, contagem, volta, em_palavras in [
            (2, "dias", "dias_uteis", (2, "dias"), "depois de 2 dias de trabalho"),
            (48, "horas", "horas_uteis", (48, "horas"), "depois de 48 horas de trabalho"),
            (0, "dias", "horas_uteis", (0, "minutos"), "na hora, no horário de trabalho"),
        ]:
            with self.subTest(atraso=atraso, unidade=unidade):
                Automacao.objects.all().delete()
                self.client.post(nova, {**base, "atraso": atraso, "unidade": unidade})
                regra = Automacao.objects.get()
                self.assertEqual(regra.contagem, contagem)
                form = self.client.get(reverse("automacoes:automacao", args=[self.slug, regra.pk])).context["form"]
                self.assertEqual((form.initial["atraso"], form.initial["unidade"], form.initial["so_no_horario"]), (*volta, True))
                self.assertContains(self.client.get(lista), em_palavras)
                outro = trabalho.criar_fluxo(self.organizacao, "Outro", self.ana)
                servicos.importar_fluxo(outro, servicos.exportar_fluxo(self.comercial))
                self.assertEqual(Automacao.objects.get(coluna__fluxo=outro).contagem, contagem)
