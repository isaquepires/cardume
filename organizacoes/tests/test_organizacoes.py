from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from organizacoes import servicos
from organizacoes.models import Membro, Organizacao
from trabalho.tests.fabrica import membro, organizacao_com_admin, pessoa


class OrganizacaoTestes(TestCase):
    def test_criar_faz_de_quem_criou_o_admin_e_gera_endereco_livre(self):
        ana = pessoa("ana@example.com")
        primeira = servicos.criar_organizacao("Agência Maré", ana)
        segunda = servicos.criar_organizacao("Agência Maré", ana)
        self.assertEqual((primeira.slug, segunda.slug), ("agencia-mare", "agencia-mare-2"))
        self.assertTrue(Membro.objects.get(organizacao=primeira, usuario=ana).e_admin)
        with self.assertRaises(ValidationError):
            servicos.criar_organizacao("  ", ana)
        self.assertEqual(str(primeira), "Agência Maré")

    def test_adicionar_membro(self):
        organizacao, _ = organizacao_com_admin()
        bia = pessoa("Bia@Example.com")
        novo = servicos.adicionar_membro(organizacao, " bia@example.com ")
        self.assertEqual((novo.usuario, novo.papel), (bia, Membro.Papel.MEMBRO))
        self.assertTrue(novo.pode("cards.editar"))
        with self.assertRaises(ValidationError):
            servicos.adicionar_membro(organizacao, "bia@example.com")
        with self.assertRaises(ValidationError):
            servicos.adicionar_membro(organizacao, "ninguem@example.com")

    def test_sempre_sobra_um_admin(self):
        organizacao, ana = organizacao_com_admin()
        admin = Membro.objects.get(organizacao=organizacao, usuario=ana)
        with self.assertRaises(ValidationError):
            servicos.alterar_papel(admin, Membro.Papel.MEMBRO)
        with self.assertRaises(ValidationError):
            servicos.remover_membro(admin)
        with self.assertRaises(ValidationError):
            servicos.alterar_papel(admin, "dono")
        bia = membro(organizacao, "bia@example.com")
        outro = Membro.objects.get(organizacao=organizacao, usuario=bia)
        servicos.alterar_papel(outro, Membro.Papel.ADMIN)
        servicos.alterar_papel(admin, Membro.Papel.CONVIDADO)
        admin.refresh_from_db()
        self.assertFalse(admin.pode("cards.editar"))
        servicos.remover_membro(admin)
        self.assertFalse(Membro.objects.filter(pk=admin.pk).exists())


class TelasDeOrganizacaoTestes(TestCase):
    def test_inicio_leva_para_criar_painel_ou_lista(self):
        ana = pessoa("ana@example.com")
        self.client.force_login(ana)
        self.assertRedirects(self.client.get(reverse("inicio")), reverse("nova_organizacao"))
        resposta = self.client.post(reverse("nova_organizacao"), {"nome": "Agência Maré"})
        organizacao = Organizacao.objects.get()
        self.assertRedirects(resposta, reverse("trabalho:painel", args=[organizacao.slug]))
        self.assertRedirects(self.client.get(reverse("inicio")), reverse("trabalho:painel", args=[organizacao.slug]))
        servicos.criar_organizacao("Segunda", ana)
        resposta = self.client.get(reverse("inicio"))
        self.assertContains(resposta, "Segunda")
        self.assertEqual(self.client.get(reverse("nova_organizacao")).status_code, 200)

    def test_admin_gerencia_pessoas(self):
        organizacao, ana = organizacao_com_admin()
        bia = pessoa("bia@example.com", "Bia Lima", confirmado=True)
        self.client.force_login(ana)
        url = reverse("membros", args=[organizacao.slug])
        self.assertRedirects(self.client.post(url, {"email": "bia@example.com", "papel": "membro"}), url)
        self.assertContains(self.client.post(url, {"email": "ze@example.com", "papel": "membro"}, follow=True), "Convite enviado")
        alvo = Membro.objects.get(usuario=bia)
        self.client.post(reverse("alterar_membro", args=[organizacao.slug, alvo.pk]), {"papel": "convidado"})
        alvo.refresh_from_db()
        self.assertEqual(alvo.papel, Membro.Papel.CONVIDADO)
        self.client.post(reverse("alterar_membro", args=[organizacao.slug, alvo.pk]), {"acao": "remover"})
        self.assertFalse(Membro.objects.filter(pk=alvo.pk).exists())
        eu = Membro.objects.get(usuario=ana)
        resposta = self.client.post(reverse("alterar_membro", args=[organizacao.slug, eu.pk]), {"acao": "remover"}, follow=True)
        self.assertContains(resposta, "pelo menos um administrador")

    def test_membro_comum_nao_gerencia_pessoas(self):
        organizacao, _ = organizacao_com_admin()
        bia = membro(organizacao, "bia@example.com")
        self.client.force_login(bia)
        url = reverse("membros", args=[organizacao.slug])
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {"email": "x@example.com"}).status_code, 403)
        alvo = Membro.objects.get(usuario=bia)
        self.assertEqual(
            self.client.post(reverse("alterar_membro", args=[organizacao.slug, alvo.pk]), {"papel": "admin"}).status_code,
            403,
        )


class ContaTestes(TestCase):
    def test_cadastro_pede_nome_e_entra_pelo_email(self):
        resposta = self.client.post(
            reverse("account_signup"),
            {"nome": "Ana Souza", "email": "ana@example.com", "password1": "maré-alta-2026", "password2": "maré-alta-2026"},
        )
        self.assertEqual(resposta.status_code, 302)
        ana = get_user_model().objects.get(email="ana@example.com")
        self.assertEqual((ana.nome, ana.iniciais, ana.get_short_name(), str(ana)), ("Ana Souza", "AS", "Ana", "Ana Souza"))
        self.client.logout()
        resposta = self.client.post(reverse("account_login"), {"login": "ana@example.com", "password": "maré-alta-2026"})
        self.assertEqual(resposta.status_code, 302)

    def test_usuario_sem_nome_e_superusuario(self):
        modelo = get_user_model()
        sem_nome = modelo.objects.create_user("joao.pedro@example.com")
        self.assertEqual((sem_nome.nome_de_exibicao, sem_nome.iniciais), ("joao.pedro", "JP"))
        curto = modelo.objects.create_user("li@example.com")
        self.assertEqual(curto.iniciais, "LI")
        chefe = modelo.objects.create_superuser("chefe@example.com", "senha-forte-123")
        self.assertTrue(chefe.is_staff and chefe.is_superuser)
        with self.assertRaises(ValueError):
            modelo.objects.create_user("")
        self.assertEqual(sem_nome.get_full_name(), "joao.pedro")
