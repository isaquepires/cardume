"""Changing and deleting a task: who may, what the card's timeline tells and what the task's page shows."""

from datetime import date
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from organizacoes.models import Membro
from trabalho import servicos, sinais
from trabalho.models import Evento, Tarefa

from .fabrica import fluxo, membro, organizacao_com_admin


class EditarTarefasTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia")
        self.gil = membro(self.organizacao, "gil@example.com", papel=Membro.Papel.CONVIDADO, nome="Gil")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.fluxo.membros.add(self.gil)
        self.card = servicos.criar_card(self.organizacao, "Site", self.ana, coluna=self.fluxo.colunas.first())
        self.tarefa = servicos.criar_tarefa(
            self.organizacao, "Revisar o texto", self.ana, card=self.card, responsavel=self.gil
        )
        self.url = reverse("trabalho:tarefa", args=[self.slug, self.tarefa.pk])
        self.url_do_card = reverse("trabalho:card", args=[self.slug, self.card.numero])

    def dados(self, **mudancas):
        return {
            "titulo": self.tarefa.titulo,
            "descricao": self.tarefa.descricao,
            "responsavel": self.tarefa.responsavel_id or "",
            "prazo": self.tarefa.prazo or "",
            "prioridade": self.tarefa.prioridade,
            **mudancas,
        }

    def da_linha_do_tempo(self, tipo):
        return list(Evento.objects.filter(card=self.card, tipo=tipo))

    def test_editar_pela_pagina(self):
        self.client.force_login(self.bia)
        card = self.client.get(self.url_do_card)
        self.assertContains(card, f'href="{self.url}?voltar={self.url_do_card}"')
        self.assertNotContains(card, "tem-descricao")
        pagina = self.client.get(self.url, {"voltar": self.url_do_card})
        self.assertContains(pagina, "Salvar a tarefa")
        self.assertContains(pagina, 'value="Revisar o texto"')
        novos = self.dados(titulo="Revisar os textos", descricao="Os três.", responsavel=self.bia.pk, prazo="2027-01-15")
        resposta = self.client.post(self.url, {**novos, "voltar": self.url_do_card}, follow=True)
        self.assertRedirects(resposta, self.url_do_card)
        self.tarefa.refresh_from_db()
        self.assertEqual(
            (self.tarefa.titulo, self.tarefa.descricao, self.tarefa.responsavel, self.tarefa.prazo),
            ("Revisar os textos", "Os três.", self.bia, date(2027, 1, 15)),
        )
        self.assertContains(resposta, "alterou título, descrição, responsável, prazo na tarefa Revisar os textos.")
        self.assertContains(resposta, "tem-descricao")

    def test_salvar_sem_mudar_nada_nao_deixa_rastro(self):
        self.client.force_login(self.ana)
        self.client.post(self.url, self.dados())
        self.assertEqual(self.da_linha_do_tempo("tarefa_editada"), [])

    def test_formulario_invalido_mostra_o_erro(self):
        self.client.force_login(self.ana)
        resposta = self.client.post(self.url, self.dados(titulo=""))
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "errorlist")
        self.tarefa.refresh_from_db()
        self.assertEqual(self.tarefa.titulo, "Revisar o texto")

    def test_quem_nao_gerencia_so_ve_e_conclui_a_sua(self):
        servicos.editar_tarefa(self.tarefa, self.ana, descricao="Até o rodapé.")
        self.client.force_login(self.gil)
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "Até o rodapé.")
        self.assertContains(pagina, "Concluir a tarefa")
        self.assertNotContains(pagina, "Salvar a tarefa")
        self.assertNotContains(pagina, "Apagar a tarefa")
        self.assertEqual(self.client.post(self.url, self.dados(titulo="Outra")).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"acao": "apagar"}).status_code, 403)
        # a loose task of their own, they may change and delete
        dele = servicos.criar_tarefa(self.organizacao, "Minha", self.gil, responsavel=self.gil)
        url = reverse("trabalho:tarefa", args=[self.slug, dele.pk])
        self.assertContains(self.client.get(url), "Tarefa solta, sem card")
        self.assertRedirects(self.client.post(url, {"acao": "apagar"}), reverse("trabalho:tarefas", args=[self.slug]))
        self.assertFalse(Tarefa.objects.filter(pk=dele.pk).exists())

    def test_apagar(self):
        self.client.force_login(self.bia)
        resposta = self.client.post(self.url, {"acao": "apagar"}, follow=True)
        self.assertRedirects(resposta, self.url_do_card)
        self.assertContains(resposta, "Tarefa Revisar o texto apagada.")
        self.assertContains(resposta, "apagou a tarefa Revisar o texto.")
        self.assertFalse(Tarefa.objects.exists())
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_tarefa_privada_nao_deixa_rastro_nem_aparece_para_os_outros(self):
        privada = servicos.criar_tarefa(self.organizacao, "Desconto", self.ana, card=self.card, privada=True)
        servicos.editar_tarefa(privada, self.ana, titulo="Desconto de 10%")
        servicos.apagar_tarefa(privada, self.ana)
        for tipo in ("tarefa_editada", "tarefa_apagada"):
            self.assertEqual(self.da_linha_do_tempo(tipo), [])
        outra = servicos.criar_tarefa(self.organizacao, "Multa", self.ana, card=self.card, privada=True)
        self.client.force_login(self.bia)
        url = reverse("trabalho:tarefa", args=[self.slug, outra.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"acao": "apagar"}).status_code, 404)

    def test_grupo_e_privacidade_no_formulario(self):
        grupo = servicos.criar_grupo_de_tarefas(self.card, "Textos")
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.url), "Sem grupo")
        self.client.post(self.url, self.dados(grupo=grupo.pk, privada="on"))
        self.tarefa.refresh_from_db()
        self.assertEqual((self.tarefa.grupo, self.tarefa.privada), (grupo, True))
        # turned off, both leave the form, and saving it leaves them as they are
        self.organizacao.recursos_desligados = ["tarefas_privadas", "grupos_de_tarefas"]
        self.organizacao.save()
        pagina = self.client.get(self.url)
        self.assertNotContains(pagina, 'name="grupo"')
        self.assertNotContains(pagina, 'name="privada"')
        self.client.post(self.url, self.dados(titulo="Revisar tudo"))
        self.tarefa.refresh_from_db()
        self.assertEqual((self.tarefa.titulo, self.tarefa.grupo, self.tarefa.privada), ("Revisar tudo", grupo, True))

    def test_responsavel_que_saiu_continua_ate_escolherem_outro(self):
        Membro.objects.get(usuario=self.gil).delete()
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.url), f'<option value="{self.gil.pk}" selected>')
        self.client.post(self.url, self.dados(titulo="Revisar já"))
        self.tarefa.refresh_from_db()
        self.assertEqual((self.tarefa.titulo, self.tarefa.responsavel), ("Revisar já", self.gil))

    def test_servico_recusa_o_que_nao_cabe(self):
        outro = servicos.criar_card(self.organizacao, "Outro", self.ana)
        grupo = servicos.criar_grupo_de_tarefas(outro, "De outro card")
        _outra, dona = organizacao_com_admin("Outra", "dona@example.com")
        for valores in ({"titulo": "  "}, {"grupo": grupo}, {"responsavel": dona}):
            with self.subTest(valores=valores), self.assertRaises(ValidationError):
                servicos.editar_tarefa(self.tarefa, self.ana, **valores)
        with self.assertRaises(TypeError):
            servicos.editar_tarefa(self.tarefa, self.ana, concluida_em=None)

    def test_sinais(self):
        ouvidos = mock.Mock()
        for sinal in (sinais.tarefa_editada, sinais.tarefa_apagada):
            sinal.connect(ouvidos, weak=False)
            self.addCleanup(sinal.disconnect, ouvidos)
        pk = self.tarefa.pk
        with self.captureOnCommitCallbacks(execute=True):
            servicos.editar_tarefa(self.tarefa, self.ana, responsavel=self.bia)
        editada = ouvidos.call_args.kwargs
        self.assertEqual((editada["campos"], editada["antes"]), (["responsavel"], {"responsavel": self.gil}))
        with self.captureOnCommitCallbacks(execute=True):
            servicos.apagar_tarefa(self.tarefa, self.ana)
        self.assertEqual(ouvidos.call_args.kwargs["tarefa"].pk, pk)

    def test_sinal_da_tarefa_apagada_leva_as_tags(self):
        ouvidos = mock.Mock()
        sinais.tarefa_apagada.connect(ouvidos, weak=False)
        self.addCleanup(sinais.tarefa_apagada.disconnect, ouvidos)
        urgente = servicos.criar_tag(self.organizacao, "Urgente")
        servicos.editar_tarefa(self.tarefa, self.ana, tags=[urgente])
        with self.captureOnCommitCallbacks(execute=True):
            servicos.apagar_tarefa(self.tarefa, self.ana)
        self.assertEqual(list(ouvidos.call_args.kwargs["tarefa"].tags.all()), [urgente])

    def test_descricao_na_nova_tarefa_solta(self):
        self.client.force_login(self.bia)
        url = reverse("trabalho:tarefas", args=[self.slug])
        self.client.post(url, {"titulo": "Ligar", "descricao": "Falar com a Lu.", "responsavel": self.bia.pk, "prioridade": 2})
        self.assertEqual(Tarefa.objects.get(titulo="Ligar").descricao, "Falar com a Lu.")
