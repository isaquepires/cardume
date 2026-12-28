"""Sign-up open to anyone, or only to people invited to an organization (CADASTRO_ABERTO=False)."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from organizacoes import servicos
from organizacoes.models import Convite, Membro
from trabalho.tests.fabrica import organizacao_com_admin

SENHA = "uma-senha-de-teste-1"


class CadastroTests(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.convite = servicos.convidar(self.organizacao, "bia@example.com", por=self.ana)
        self.do_convite = reverse("convite", args=[self.convite.chave])
        self.cadastro = reverse("account_signup")

    def cadastrar(self, email, proximo=None):
        dados = {"email": email, "password1": SENHA, "password2": SENHA, "nome": "Bia"}
        return self.client.post(self.cadastro, dados | ({"next": proximo} if proximo else {}))

    def existe(self, email):
        return get_user_model().objects.filter(email=email).exists()

    def test_aberto(self):
        self.assertContains(self.client.get(reverse("account_login")), self.cadastro)
        self.cadastrar("caio@example.com")
        self.assertTrue(self.existe("caio@example.com"))

    @override_settings(CADASTRO_ABERTO=False)
    def test_fechado_para_quem_nao_tem_convite(self):
        entrar = self.client.get(reverse("account_login"))
        self.assertNotContains(entrar, self.cadastro)
        self.assertContains(entrar, "As contas são criadas por convite")
        for proximo in (None, "/", "/convite/inventado/", "/o/agencia/", "http://[", f"/convite/{self.convite.chave}"):
            resposta = self.client.get(self.cadastro, {"next": proximo} if proximo else {})
            self.assertContains(resposta, "Cadastro fechado", msg_prefix=str(proximo))
            self.cadastrar("caio@example.com", proximo)
            self.cadastrar("bia@example.com", proximo)
        self.assertFalse(self.existe("caio@example.com") or self.existe("bia@example.com"))

    @override_settings(CADASTRO_ABERTO=False)
    def test_fechado_quem_tem_convite_cria_a_conta_com_o_email_dele(self):
        self.assertContains(self.client.get(self.do_convite), f"{self.cadastro}?next={self.do_convite}")
        self.assertContains(self.client.get(self.cadastro, {"next": self.do_convite}), 'name="password1"')
        resposta = self.cadastrar("caio@example.com", self.do_convite)
        self.assertContains(resposta, "Crie a conta com o e-mail que recebeu o convite.")
        self.assertFalse(self.existe("caio@example.com"))
        self.assertRedirects(self.cadastrar("Bia@Example.com", self.do_convite), self.do_convite)
        self.client.post(self.do_convite)
        self.assertTrue(Membro.objects.filter(organizacao=self.organizacao, usuario__email="bia@example.com").exists())

    @override_settings(CADASTRO_ABERTO=False)
    def test_convite_vencido_nao_abre(self):
        Convite.objects.update(expira_em=timezone.now() - timedelta(minutes=1))
        self.assertContains(self.client.get(self.cadastro, {"next": self.do_convite}), "Cadastro fechado")

    @override_settings(CADASTRO_ABERTO=False)
    def test_quem_ja_tem_conta_entra(self):
        self.ana.set_password(SENHA)
        self.ana.save()
        resposta = self.client.post(reverse("account_login"), {"login": self.ana.email, "password": SENHA, "next": self.do_convite})
        self.assertRedirects(resposta, self.do_convite)
