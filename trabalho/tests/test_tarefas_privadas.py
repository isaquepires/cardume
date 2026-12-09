"""Private tasks: seen only by their creator, their assignee and whoever sees everything."""

from django.test import TestCase
from django.urls import reverse

from organizacoes import servicos as organizacoes
from trabalho import servicos
from trabalho.models import Evento, Tarefa

from .fabrica import fluxo, membro, membro_de, organizacao_com_admin


class TarefasPrivadasTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.bia = membro(self.organizacao, "bia@example.com")
        self.caio = membro(self.organizacao, "caio@example.com")
        self.dora = membro(self.organizacao, "dora@example.com")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.card = servicos.criar_card(self.organizacao, "Site", self.ana, coluna=self.fluxo.colunas.first())
        self.publica = servicos.criar_tarefa(self.organizacao, "Revisar o texto", self.bia, card=self.card)
        self.privada = servicos.criar_tarefa(
            self.organizacao, "Negociar o desconto", self.bia, card=self.card, responsavel=self.caio, privada=True
        )
        self.url_do_card = reverse("trabalho:card", args=[self.slug, self.card.numero])

    def visiveis(self, usuario):
        return set(Tarefa.objects.visiveis_para(membro_de(self.organizacao, usuario)).values_list("titulo", flat=True))

    def test_quem_ve_a_tarefa_privada(self):
        todas = {"Revisar o texto", "Negociar o desconto"}
        for usuario, esperadas in ((self.ana, todas), (self.bia, todas), (self.caio, todas), (self.dora, {"Revisar o texto"})):
            with self.subTest(usuario=usuario.email):
                self.assertEqual(self.visiveis(usuario), esperadas)

    def test_pagina_do_card_e_quadro(self):
        self.client.force_login(self.dora)
        self.assertNotContains(self.client.get(self.url_do_card), "Negociar o desconto")
        quadro = self.client.get(reverse("trabalho:quadro", args=[self.slug, self.fluxo.pk]))
        self.assertContains(quadro, "0/1 tarefas")
        url = reverse("trabalho:alternar_tarefa", args=[self.slug, self.privada.pk])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.caio)
        card = self.client.get(self.url_do_card)
        self.assertContains(card, "Negociar o desconto")
        self.assertContains(card, '<span class="selo selo-neutro">Privada</span>', html=True)
        self.assertContains(self.client.get(reverse("trabalho:quadro", args=[self.slug, self.fluxo.pk])), "0/2 tarefas")
        self.client.post(url)
        self.privada.refresh_from_db()
        self.assertTrue(self.privada.concluida)

    def test_linha_do_tempo_nao_mostra_a_tarefa_privada(self):
        servicos.concluir_tarefa(self.privada, self.caio)
        servicos.reabrir_tarefa(self.privada, self.caio)
        titulos = [evento.dados.get("titulo") for evento in Evento.objects.filter(card=self.card)]
        self.assertIn("Revisar o texto", titulos)
        self.assertNotIn("Negociar o desconto", titulos)

    def test_perfil_que_ve_tudo(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Gestão", ["fluxos.ver_publicos", "organizacao.ver_tudo"])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.dora), f"perfil:{perfil.pk}")
        self.assertIn("Negociar o desconto", self.visiveis(self.dora))

    def test_criar_pela_pagina_do_card(self):
        self.client.force_login(self.bia)
        self.assertContains(self.client.get(self.url_do_card), 'name="tarefa-privada"')
        self.client.post(
            reverse("trabalho:nova_tarefa", args=[self.slug, self.card.numero]),
            {"tarefa-titulo": "Ligar para o cliente", "tarefa-prioridade": 2, "tarefa-privada": "on"},
        )
        self.assertTrue(Tarefa.objects.get(titulo="Ligar para o cliente").privada)
        self.assertNotIn("Ligar para o cliente", self.visiveis(self.dora))

    def test_tarefa_sem_card_so_de_quem_criou_e_do_responsavel(self):
        servicos.criar_tarefa(self.organizacao, "Renovar o domínio", self.bia, responsavel=self.caio)
        self.assertIn("Renovar o domínio", self.visiveis(self.caio))
        self.assertIn("Renovar o domínio", self.visiveis(self.ana))
        self.assertNotIn("Renovar o domínio", self.visiveis(self.dora))
