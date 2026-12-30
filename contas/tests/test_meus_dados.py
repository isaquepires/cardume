"""A person's own data (LGPD, GDPR): the account page, exporting the data and erasing the account."""

import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from contas import servicos
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro, Organizacao, RegistroDeAuditoria
from trabalho import servicos as trabalho
from trabalho.models import Card, Evento, Tarefa
from trabalho.tests.fabrica import fluxo, membro, membro_de, organizacao_com_admin, pessoa

Usuario = get_user_model()


class MeusDadosTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.fluxo = fluxo(self.organizacao, self.ana)
        self.card = trabalho.criar_card(self.organizacao, "Site novo", self.bia, coluna=self.fluxo.colunas.first())
        trabalho.comentar(self.card, self.bia, "Mandei o orçamento.")
        trabalho.criar_tarefa(self.organizacao, "Ligar para o cliente", self.ana, card=self.card, responsavel=self.bia)
        self.url = reverse("contas:conta")

    def test_exportar(self):
        trabalho.favoritar_fluxo(self.fluxo, self.bia)
        self.client.force_login(self.bia)
        resposta = self.client.get(reverse("contas:exportar"))
        self.assertIn("attachment;", resposta["Content-Disposition"])
        self.assertEqual(resposta["Cache-Control"], "no-store")
        dados = json.loads(resposta.content)
        self.assertEqual(dados["conta"]["email"], "bia@example.com")
        self.assertEqual(dados["organizacoes"][0]["perfil"], "Membro")
        self.assertEqual([(card["titulo"], card["seus_papeis"]) for card in dados["cards"]], [("Site novo", ["criou"])])
        self.assertEqual(dados["tarefas"][0]["seus_papeis"], ["responsavel"])
        self.assertEqual(dados["comentarios"][0]["texto"], "Mandei o orçamento.")
        self.assertEqual(dados["registro_de_auditoria"], [])
        self.assertEqual(dados["fluxos_favoritos"], [{"organizacao": self.organizacao.slug, "fluxo": "Comercial"}])

    def test_exportar_nao_traz_o_que_e_de_outras_pessoas(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        trabalho.criar_card(outra, "Segredo da outra", beto)
        trabalho.criar_card(self.organizacao, "Card da Ana", self.ana, coluna=self.fluxo.colunas.first())
        dados = servicos.exportar_dados(self.bia)
        self.assertEqual([card["titulo"] for card in dados["cards"]], ["Site novo"])

    def test_mudar_o_nome(self):
        self.client.force_login(self.bia)
        self.client.post(self.url, {"nome": "Bia Lima Souza"})
        self.bia.refresh_from_db()
        self.assertEqual(self.bia.nome, "Bia Lima Souza")

    def test_apagar_a_conta(self):
        self.bia.set_password("uma senha qualquer")
        self.bia.save()
        self.client.force_login(self.bia)
        url = reverse("contas:apagar")
        self.assertContains(self.client.post(url, {"email": "bia@example.com", "senha": "errada"}), "Senha incorreta.")
        self.assertContains(
            self.client.post(url, {"email": "ana@example.com", "senha": "uma senha qualquer"}),
            "Não é o e-mail desta conta.",
        )
        resposta = self.client.post(url, {"email": "BIA@example.com", "senha": "uma senha qualquer"})
        self.assertRedirects(resposta, reverse("account_login"), fetch_redirect_response=False)
        self.assertFalse(Usuario.objects.filter(email="bia@example.com").exists())
        self.assertNotIn("_auth_user_id", self.client.session)
        # the organization and the work stay, credited to nobody
        self.assertTrue(Organizacao.objects.filter(pk=self.organizacao.pk).exists())
        card = Card.objects.get(pk=self.card.pk)
        self.assertIsNone(card.criado_por)
        self.assertTrue(Evento.objects.filter(card=card, texto="Mandei o orçamento.", autor=None).exists())
        self.assertIsNone(Tarefa.objects.get(titulo="Ligar para o cliente").responsavel)
        registro = self.organizacao.auditoria.first()
        self.assertEqual((registro.acao, registro.autor), (RegistroDeAuditoria.Acao.CONTA_APAGADA, None))

    def test_conta_sem_senha_confirma_pelo_email(self):
        self.client.force_login(self.bia)
        self.assertNotContains(self.client.get(self.url), 'name="senha"')
        self.client.post(reverse("contas:apagar"), {"email": "bia@example.com"})
        self.assertFalse(Usuario.objects.filter(email="bia@example.com").exists())

    def test_unica_administradora_com_outras_pessoas_nao_apaga(self):
        self.client.force_login(self.ana)
        pagina = self.client.get(self.url)
        self.assertContains(pagina, reverse("membros", args=[self.organizacao.slug]))
        self.assertNotContains(pagina, 'name="email"')
        resposta = self.client.post(reverse("contas:apagar"), {"email": "ana@example.com"}, follow=True)
        self.assertContains(resposta, "passe a administração para outra pessoa em: Agência Maré")
        self.assertTrue(Usuario.objects.filter(pk=self.ana.pk).exists())
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), Membro.Papel.ADMIN)
        self.assertEqual(servicos.organizacoes_que_impedem(self.ana), [])

    def test_organizacao_so_dela_vai_junto(self):
        sozinha, caio = organizacao_com_admin("Só do Caio", "caio@example.com")
        perfil = organizacoes.criar_perfil(sozinha, "Leitura", [])
        # a profile in use goes away with the whole organization
        organizacoes.adicionar_membro(sozinha, pessoa("dora@example.com").email, f"perfil:{perfil.pk}")
        organizacoes.remover_membro(membro_de(sozinha, Usuario.objects.get(email="dora@example.com")))
        self.client.force_login(caio)
        self.assertContains(self.client.get(self.url), "Só do Caio")
        servicos.apagar_conta(caio)
        self.assertFalse(Organizacao.objects.filter(pk=sozinha.pk).exists())
        self.assertTrue(Organizacao.objects.filter(pk=self.organizacao.pk).exists())

    def test_apagar_organizacao_com_perfil_em_uso(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", [])
        organizacoes.alterar_papel(membro_de(self.organizacao, self.bia), f"perfil:{perfil.pk}")
        self.organizacao.delete()
        self.assertFalse(Membro.objects.exists())

    def test_pagina_pede_login_e_topo_leva_a_ela(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(self.bia)
        self.assertContains(self.client.get(reverse("inicio"), follow=True), f'href="{self.url}"')
