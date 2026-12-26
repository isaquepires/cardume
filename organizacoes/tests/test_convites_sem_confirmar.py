"""Someone may open an account with another person's email and never confirm it. Until the address is confirmed, the
account gets nothing that was meant for the address: no direct membership, no invitations on its pages."""

import re

from allauth.account.models import EmailAddress, EmailConfirmationHMAC
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from contas import servicos as contas
from organizacoes import servicos
from organizacoes.models import Convite, Membro
from trabalho.tests.fabrica import organizacao_com_admin

SENHA = "uma-senha-de-teste-1"


class SemConfirmarTestes(TestCase):
    def setUp(self):
        cache.clear()  # the limit on confirmation emails to the same address counts there
        self.organizacao, self.ana = organizacao_com_admin()
        self.membros = reverse("membros", args=[self.organizacao.slug])
        # the wrong person signs up with Bia's email, on the site itself
        self.intruso = self.client_class()
        self.intruso.post(
            reverse("account_signup"), {"email": "bia@example.com", "password1": SENHA, "password2": SENHA, "nome": "Bia"}
        )
        self.bia = get_user_model().objects.get(email="bia@example.com")

    def convidar(self):
        self.client.force_login(self.ana)
        resposta = self.client.post(self.membros, {"email": "bia@example.com", "papel": "membro"}, follow=True)
        self.client.logout()
        return resposta

    def link(self, texto, padrao):
        return re.search(padrao, texto).group(0)

    def test_recebe_convite_em_vez_de_entrar(self):
        self.assertContains(self.convidar(), "Convite enviado para bia@example.com.")
        self.assertFalse(Membro.objects.filter(usuario=self.bia).exists())
        self.assertIn(Convite.objects.get().chave, mail.outbox[-1].body)

    def test_a_conta_nao_ve_o_convite(self):
        self.convidar()
        inicio = self.intruso.get(reverse("inicio"), follow=True)
        self.assertNotContains(inicio, self.organizacao.nome)
        self.assertNotContains(inicio, Convite.objects.get().chave)
        self.assertContains(inicio, reverse("account_email"))
        self.assertEqual(contas.exportar_dados(self.bia)["convites"], [])
        # confirmed, it does
        EmailAddress.objects.filter(user=self.bia).update(verified=True)
        self.assertContains(self.intruso.get(reverse("inicio")), Convite.objects.get().chave)
        self.assertEqual(contas.exportar_dados(self.bia)["convites"][0]["organizacao"], self.organizacao.nome)

    def test_confirmado_entra_na_hora(self):
        EmailAddress.objects.filter(user=self.bia).update(verified=True)
        self.assertContains(self.convidar(), "Bia entrou na organização.")

    def test_quem_ja_e_membro(self):
        Membro.objects.create(organizacao=self.organizacao, usuario=self.bia)
        self.assertContains(self.convidar(), "já faz parte da organização")
        self.assertFalse(Convite.objects.exists())

    def test_a_dona_do_email_aceita_e_o_intruso_fica_de_fora(self):
        """The whole story: the intruder also put an address of their own in the account, to open it again later."""
        EmailAddress.objects.create(user=self.bia, email="intruso@example.net", verified=True)
        self.convidar()
        convite = Convite.objects.get()
        # Bia opens the link, and gets the account that has her email with a new password
        self.client.post(reverse("account_reset_password"), {"email": "bia@example.com"})
        caminho = self.link(mail.outbox[-1].body, r"/contas/password/reset/key/\S+")
        pagina = self.client.get(caminho, follow=True)
        nova = {"password1": "outra-senha-de-teste-2", "password2": "outra-senha-de-teste-2"}
        self.client.post(pagina.redirect_chain[-1][0], nova)
        self.client.post(reverse("account_login"), {"login": "bia@example.com", "password": nova["password1"]})
        self.client.post(reverse("convite", args=[convite.chave]))
        self.assertTrue(Membro.objects.filter(organizacao=self.organizacao, usuario=self.bia).exists())

        painel = reverse("trabalho:painel", args=[self.organizacao.slug])
        self.assertEqual(self.client.get(painel).status_code, 200)
        self.assertEqual(self.intruso.get(painel).status_code, 302, "the old password's session is over")
        enviados = len(mail.outbox)
        self.intruso.post(reverse("account_reset_password"), {"email": "intruso@example.net"})
        self.assertFalse(
            any("/password/reset/key/" in mensagem.body for mensagem in mail.outbox[enviados:]),
            "the intruder's address must not open the account anymore",
        )

    def test_confirmar_o_email_tira_os_outros_enderecos(self):
        """Confirmed before the invitation, the account joins right away: the intruder's address must be gone by then."""
        EmailAddress.objects.create(user=self.bia, email="intruso@example.net", verified=True)
        caminho = self.link(mail.outbox[0].body, r"/contas/confirm-email/[^/\s]+/")
        self.client.post(caminho)
        self.assertEqual(list(self.bia.emailaddress_set.values_list("email", "verified")), [("bia@example.com", True)])
        # an extra address confirmed later, by whoever has the account now, takes nothing away
        extra = EmailAddress.objects.create(user=self.bia, email="bia@casa.example")
        self.client.post(reverse("account_confirm_email", args=[EmailConfirmationHMAC(extra).key]))
        self.assertEqual(self.bia.emailaddress_set.filter(verified=True).count(), 2)

    def test_quem_confirmou_guarda_os_outros_enderecos(self):
        EmailAddress.objects.filter(user=self.bia).update(verified=True)
        EmailAddress.objects.create(user=self.bia, email="bia@casa.example", verified=True)
        convite = Convite.objects.create(organizacao=self.organizacao, email="bia@example.com", expira_em="2099-01-01T00:00Z")
        servicos.aceitar_convite(Convite.objects.get(pk=convite.pk), self.bia)
        self.assertEqual(EmailAddress.objects.filter(user=self.bia).count(), 2)
