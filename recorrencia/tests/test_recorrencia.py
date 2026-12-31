"""Recurring tasks: the series' dates, the next occurrence on completion and the pages."""

from datetime import date, time, timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from recorrencia import servicos
from recorrencia.models import Recorrencia
from trabalho import servicos as trabalho
from trabalho.models import Card, Evento, Tarefa
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin

Unidade = Recorrencia.Unidade


class DatasTestes(TestCase):
    def regra(self, unidade, intervalo=1, inicio=date(2026, 1, 31)):
        return Recorrencia(unidade=unidade, intervalo=intervalo, inicio=inicio)

    def test_descricao(self):
        textos = [
            self.regra(unidade, intervalo).descricao()
            for unidade, intervalo in (
                (Unidade.DIA, 1), (Unidade.SEMANA, 1), (Unidade.MES, 1), (Unidade.ANO, 1),
                (Unidade.DIA, 3), (Unidade.SEMANA, 2), (Unidade.MES, 6), (Unidade.ANO, 2),
            )
        ]
        self.assertEqual(
            textos,
            [
                "todo dia", "toda semana", "todo mês", "todo ano",
                "a cada 3 dias", "a cada 2 semanas", "a cada 6 meses", "a cada 2 anos",
            ],
        )

    def test_meses_curtos_nao_mudam_o_dia_da_serie(self):
        mensal = self.regra(Unidade.MES)
        self.assertEqual([mensal.data(k) for k in (1, 2, 3)], [date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)])
        bissexto = self.regra(Unidade.ANO, inicio=date(2028, 2, 29))
        self.assertEqual([bissexto.data(1), bissexto.data(4)], [date(2029, 2, 28), date(2032, 2, 29)])

    def test_proxima(self):
        semanal = self.regra(Unidade.SEMANA, inicio=date(2026, 12, 7))
        # completed early or on time: the next date of the series
        self.assertEqual(semanal.proxima(date(2026, 12, 7), date(2026, 12, 3)), date(2026, 12, 14))
        # completed late: the first date that has not passed
        self.assertEqual(semanal.proxima(date(2026, 12, 7), date(2026, 12, 22)), date(2026, 12, 28))
        self.assertEqual(semanal.proxima(date(2026, 12, 7), date(2026, 12, 21)), date(2026, 12, 21))
        diaria = self.regra(Unidade.DIA, inicio=date(2024, 1, 1))
        self.assertEqual(diaria.proxima(date(2024, 1, 1), date(2026, 6, 15)), date(2026, 6, 15))
        trimestral = self.regra(Unidade.MES, 3, inicio=date(2026, 1, 31))
        self.assertEqual(trimestral.proxima(date(2026, 1, 31), date(2026, 9, 1)), date(2026, 10, 31))


class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.comercial = fluxo(self.organizacao, self.ana)
        self.card = trabalho.criar_card(self.organizacao, "Café Grão", self.ana, coluna=self.comercial.colunas.first())
        self.hoje = timezone.localdate()

    def tarefa(self, titulo="Enviar o relatório", **outros):
        dados = {"card": self.card, "responsavel": self.bia, "prazo": self.hoje + timedelta(days=2), **outros}
        return trabalho.criar_tarefa(self.organizacao, titulo, self.ana, **dados)

    def concluir(self, tarefa, autor=None):
        with self.captureOnCommitCallbacks(execute=True):
            trabalho.concluir_tarefa(tarefa, autor or self.bia)


class ProximaTestes(Base):
    def test_concluir_cria_a_proxima_e_leva_a_regra(self):
        mensal = trabalho.criar_tag(self.organizacao, "Mensal")
        tarefa = self.tarefa(descricao="Com os números do mês.", prioridade=Tarefa.Prioridade.ALTA, tags=[mensal], marco=True, hora=time(9))
        servicos.repetir(tarefa, Unidade.SEMANA, 1)
        self.concluir(tarefa)
        nova = Tarefa.objects.exclude(pk=tarefa.pk).get()
        self.assertEqual(
            (nova.titulo, nova.descricao, nova.card, nova.responsavel, nova.prioridade, nova.criada_por),
            (tarefa.titulo, tarefa.descricao, self.card, self.bia, Tarefa.Prioridade.ALTA, self.ana),
        )
        self.assertEqual(
            (nova.prazo, nova.hora, list(nova.tags.all()), nova.marco),
            (tarefa.prazo + timedelta(weeks=1), time(9), [mensal], True),
        )
        regra = Recorrencia.objects.get()
        self.assertEqual((regra.tarefa, regra.anterior), (nova, tarefa))
        criada = self.card.eventos.filter(tipo=Evento.Tipo.TAREFA_CRIADA).first()
        self.assertEqual((criada.autor, criada.dados["titulo"]), (self.ana, tarefa.titulo))

        # the completed one no longer repeats: reopening and completing it again creates nothing
        trabalho.reabrir_tarefa(tarefa, self.bia)
        self.concluir(tarefa)
        self.assertEqual(Tarefa.objects.count(), 2)

        servicos.preparar_tarefas(tarefas := [tarefa, nova])
        self.assertEqual((tarefas[0].repeticao, tarefas[0].repeticao_seguinte), (None, nova))
        self.assertEqual((tarefas[1].repeticao, tarefas[1].repeticao_seguinte), (regra, None))

    def test_tarefa_sem_prazo_e_privada_solta(self):
        tarefa = trabalho.criar_tarefa(self.organizacao, "Conferir o caixa", self.ana, responsavel=self.bia, privada=True)
        servicos.repetir(tarefa, Unidade.DIA, 1)
        self.assertEqual(Recorrencia.objects.get().inicio, self.hoje)
        self.concluir(tarefa)
        nova = Tarefa.objects.exclude(pk=tarefa.pk).get()
        self.assertEqual((nova.prazo, nova.privada, nova.card, nova.criada_por), (self.hoje + timedelta(days=1), True, None, self.ana))

    def test_fim_da_serie(self):
        tarefa = self.tarefa()
        servicos.repetir(tarefa, Unidade.SEMANA, 1, termina_em=tarefa.prazo + timedelta(days=3))
        self.concluir(tarefa)
        self.assertEqual(Tarefa.objects.count(), 1)
        self.assertFalse(Recorrencia.objects.exists())

        outra = self.tarefa()
        servicos.repetir(outra, Unidade.SEMANA, 1)
        trabalho.alterar_status(self.card, Card.Status.FINALIZADO, self.ana)
        self.concluir(outra)
        self.assertEqual(Tarefa.objects.filter(concluida_em__isnull=True).count(), 0)
        self.assertFalse(Recorrencia.objects.exists())

    def test_responsavel_que_saiu_e_modulo_desligado(self):
        tarefa = self.tarefa()
        servicos.repetir(tarefa, Unidade.MES, 1)
        Membro.objects.filter(usuario=self.bia).delete()
        self.concluir(tarefa, self.ana)
        self.assertIsNone(Tarefa.objects.exclude(pk=tarefa.pk).get().responsavel)

        outra = self.tarefa(responsavel=None)
        servicos.repetir(outra, Unidade.MES, 1)
        organizacoes.escolher_modulos(self.organizacao, [])
        self.concluir(outra, self.ana)
        self.assertEqual(Tarefa.objects.filter(concluida_em__isnull=True).count(), 1)

    def test_falha_nao_desfaz_a_conclusao(self):
        tarefa = self.tarefa()
        servicos.repetir(tarefa, Unidade.SEMANA, 1)
        with mock.patch.object(servicos, "criar_a_proxima", side_effect=RuntimeError("falhou")):
            with self.assertLogs("recorrencia.servicos", level="ERROR"):
                self.concluir(tarefa)
        tarefa.refresh_from_db()
        self.assertTrue(tarefa.concluida)


class PaginasTestes(Base):
    def test_apagar_a_tarefa_encerra_a_repeticao(self):
        tarefa = self.tarefa()
        url = reverse("trabalho:tarefa", args=[self.slug, tarefa.pk])
        self.client.force_login(self.ana)
        self.assertNotContains(self.client.get(url), "também encerra a repetição")
        servicos.repetir(tarefa, Unidade.SEMANA, 1)
        self.assertContains(self.client.get(url), "também encerra a repetição")
        self.client.post(url, {"acao": "apagar"})
        self.assertFalse(Recorrencia.objects.exists())

    def test_a_proxima_fica_no_mesmo_grupo(self):
        grupo = trabalho.criar_grupo_de_tarefas(self.card, "Relatórios")
        tarefa = self.tarefa(grupo=grupo)
        servicos.repetir(tarefa, Unidade.SEMANA, 1)
        self.concluir(tarefa)
        self.assertEqual(Tarefa.objects.latest("pk").grupo, grupo)

    def setUp(self):
        super().setUp()
        self.minha = self.tarefa()
        self.url = reverse("recorrencia:tarefa", args=[self.slug, self.minha.pk])
        self.pagina_do_card = reverse("trabalho:card", args=[self.slug, self.card.numero])

    def test_virar_card_encerra_a_repeticao(self):
        servicos.repetir(self.minha, Unidade.SEMANA, 1)
        self.client.force_login(self.ana)
        pagina = self.client.get(reverse("trabalho:tarefa", args=[self.slug, self.minha.pk]))
        self.assertContains(pagina, "transformá-la em card encerra a repetição")
        self.client.post(reverse("trabalho:transformar_em_card", args=[self.slug, self.minha.pk]), {"virar-coluna": ""})
        self.assertFalse(Recorrencia.objects.exists())

    def test_repetir_mudar_e_parar(self):
        self.client.force_login(self.bia)
        tarefas = reverse("trabalho:tarefas", args=[self.slug])
        lista = self.client.get(tarefas)
        self.assertContains(lista, f'href="{self.url}?voltar=/o/{self.slug}/tarefas/"')
        self.assertContains(lista, "↻ repetir")
        self.assertEqual(self.client.get(self.url).context["form"].initial["frequencia"], "semana")

        resposta = self.client.post(self.url, {"frequencia": "mes", "termina_em": "", "voltar": tarefas})
        self.assertRedirects(resposta, tarefas)
        regra = Recorrencia.objects.get()
        self.assertEqual((regra.unidade, regra.intervalo, regra.inicio), (Unidade.MES, 1, self.minha.prazo))
        self.assertContains(self.client.get(tarefas), "↻ todo mês")
        self.assertContains(self.client.get(self.pagina_do_card), "↻ todo mês")
        formulario = self.client.get(self.url)
        self.assertEqual(formulario.context["form"].initial["frequencia"], "mes")
        self.assertEqual(formulario.context["exemplos"][0], regra.proxima(self.minha.prazo, self.hoje))

        self.client.post(self.url, {"frequencia": "trimestre", "termina_em": str(self.hoje + timedelta(days=365))})
        regra.refresh_from_db()
        self.assertEqual((regra.unidade, regra.intervalo), (Unidade.MES, 3))
        self.assertRedirects(self.client.post(self.url, {"acao": "parar"}), self.pagina_do_card)
        self.assertFalse(Recorrencia.objects.exists())

    def test_concluir_pelo_quadro_de_tarefas_mostra_a_proxima(self):
        servicos.repetir(self.minha, Unidade.SEMANA, 1)
        self.client.force_login(self.bia)
        alternar = reverse("trabalho:alternar_tarefa", args=[self.slug, self.minha.pk])
        # in a TestCase the commit callbacks run after the response; in a request they run before it is drawn
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(alternar, {"voltar": "/"}, headers={"HX-Request": "true"})
        proxima = (self.minha.prazo + timedelta(weeks=1)).strftime("%d/%m/%Y")
        tarefas = self.client.get(reverse("trabalho:tarefas", args=[self.slug]))
        self.assertContains(tarefas, f"↻ a próxima vence em {proxima}")
        self.assertContains(tarefas, "↻ toda semana")

    def test_validacao_e_tarefa_concluida(self):
        self.client.force_login(self.bia)
        resposta = self.client.post(self.url, {"frequencia": "semana", "termina_em": str(self.minha.prazo)})
        self.assertContains(resposta, "Escolha uma data depois do prazo desta tarefa.")
        trabalho.concluir_tarefa(self.minha, self.bia)
        resposta = self.client.get(self.url, follow=True)
        self.assertContains(resposta, "Só uma tarefa aberta pode se repetir.")
        self.assertFalse(Recorrencia.objects.exists())

    def test_quem_pode(self):
        caio = membro(self.organizacao, "caio@example.com", nome="Caio Prado")
        perfil = organizacoes.criar_perfil(self.organizacao, "Sem gerir", ["fluxos.ver_publicos", "cards.editar"])
        organizacoes.alterar_papel(membro_de(self.organizacao, caio), f"perfil:{perfil.pk}")
        self.client.force_login(caio)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertNotContains(self.client.get(self.pagina_do_card), "↻ repetir")
        servicos.repetir(self.minha, Unidade.SEMANA, 1)
        pagina = self.client.get(self.pagina_do_card)
        self.assertContains(pagina, '<span class="repeticao">↻ toda semana</span>', html=True)

        privada = trabalho.criar_tarefa(self.organizacao, "Particular", self.ana, privada=True)
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(reverse("recorrencia:tarefa", args=[self.slug, privada.pk])).status_code, 404)

        organizacoes.escolher_modulos(self.organizacao, [])
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertNotContains(self.client.get(self.pagina_do_card), "↻")
