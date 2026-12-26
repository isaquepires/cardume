"""Invitations by email: who gets one, the link, accepting it, and what admins see and do with pending ones."""

from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from organizacoes import servicos
from organizacoes.models import Convite, Membro, RegistroDeAuditoria
from trabalho.tests.fabrica import membro, organizacao_com_admin, pessoa


class ConvitesTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        self.url = reverse("membros", args=[self.slug])

    def test_convidar_e_aceitar(self):
        self.client.force_login(self.ana)
        resposta = self.client.post(self.url, {"email": " Ze@Example.com ", "papel": "convidado"}, follow=True)
        self.assertContains(resposta, "Convite enviado para ze@example.com.")
        convite = Convite.objects.get()
        self.assertEqual((convite.email, convite.papel, convite.convidado_por), ("ze@example.com", "convidado", self.ana))
        self.assertContains(resposta, convite.chave)
        self.assertEqual(mail.outbox[-1].to, ["ze@example.com"])
        self.assertIn(reverse("convite", args=[convite.chave]), mail.outbox[-1].body)
        self.assertIn("Ana", mail.outbox[-1].body)

        self.client.logout()
        link = reverse("convite", args=[convite.chave])
        pagina = self.client.get(link)
        self.assertContains(pagina, "Criar conta")
        self.assertContains(pagina, f"?next={link}")
        bia = pessoa("bia@example.com")
        self.client.force_login(bia)
        self.assertContains(self.client.get(link), "e você entrou como bia@example.com")
        self.client.post(link)
        self.assertFalse(Membro.objects.filter(usuario=bia).exists())

        ze = pessoa("ZE@example.com", "Zé", confirmado=True)
        self.client.force_login(ze)
        self.assertContains(self.client.get(reverse("inicio")), "Convites para você")
        self.assertRedirects(self.client.post(link), reverse("trabalho:painel", args=[self.slug]))
        self.assertEqual(Membro.objects.get(usuario=ze).papel, Membro.Papel.CONVIDADO)
        self.assertFalse(Convite.objects.exists())
        self.assertEqual(self.client.get(link).status_code, 404)
        registro = RegistroDeAuditoria.objects.filter(acao="membro_adicionado").get()
        self.assertEqual((registro.autor, registro.pessoa), (self.ana, ze))

    def test_quem_ja_tem_conta_entra_e_recebe_aviso(self):
        pessoa("bia@example.com", "Bia", confirmado=True)
        self.client.force_login(self.ana)
        self.assertContains(self.client.post(self.url, {"email": "bia@example.com", "papel": "membro"}, follow=True), "Bia entrou na organização.")
        self.assertEqual(mail.outbox[-1].to, ["bia@example.com"])
        self.assertIn(reverse("trabalho:painel", args=[self.slug]), mail.outbox[-1].body)

    def test_reenviar_cancelar_e_vencer(self):
        convite = servicos.convidar(self.organizacao, "ze@example.com", por=self.ana)
        self.client.force_login(self.ana)
        alterar = reverse("alterar_convite", args=[self.slug, convite.pk])
        Convite.objects.update(expira_em=timezone.now() + timedelta(days=1))
        self.client.post(alterar, {"acao": "reenviar"})
        convite.refresh_from_db()
        self.assertGreater(convite.expira_em, timezone.now() + timedelta(days=13))
        self.assertEqual(len(mail.outbox), 1)
        with mock.patch("organizacoes.servicos.send_mail", side_effect=OSError("sem servidor")), self.assertLogs("cardume.convites", "ERROR"):
            resposta = self.client.post(alterar, {"acao": "reenviar"}, follow=True)
        self.assertContains(resposta, "mas o e-mail não saiu")
        self.assertContains(self.client.post(alterar, {"acao": "cancelar"}, follow=True), "Convite de ze@example.com cancelado.")
        self.assertFalse(Convite.objects.exists())
        acoes = list(RegistroDeAuditoria.objects.values_list("acao", flat=True))
        self.assertEqual(acoes.count("convite_enviado"), 3)
        self.assertIn("convite_cancelado", acoes)

        vencido = servicos.convidar(self.organizacao, "lu@example.com", por=self.ana)
        Convite.objects.update(expira_em=timezone.now() - timedelta(minutes=1))
        self.assertContains(self.client.get(reverse("convite", args=[vencido.chave])), "Convite não encontrado", status_code=404)
        lu = pessoa("lu@example.com")
        vencido.refresh_from_db()
        with self.assertRaisesMessage(Exception, "venceu"):
            servicos.aceitar_convite(vencido, lu)
        self.assertNotContains(self.client.get(self.url), vencido.chave)
        call_command("trabalhador", "--uma-vez")
        self.assertFalse(Convite.objects.exists(), "the worker clears expired invitations")

    def test_exportacao_e_conta_apagada(self):
        from contas import servicos as contas

        servicos.convidar(self.organizacao, "ze@example.com", por=self.ana)
        ze = pessoa("ze@example.com", confirmado=True)
        self.assertEqual(contas.exportar_dados(ze)["convites"][0]["organizacao"], self.organizacao.nome)
        contas.apagar_conta(ze)
        self.assertFalse(Convite.objects.exists())

    def test_perfil_apagado_e_quem_pode(self):
        perfil = servicos.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos"])
        convite = servicos.convidar(self.organizacao, "ze@example.com", f"perfil:{perfil.pk}", por=self.ana)
        self.assertEqual(convite.acesso, "Leitura")
        perfil.delete()
        convite.refresh_from_db()
        self.assertEqual((convite.acesso, str(convite)), ("Membro", "ze@example.com"))
        ze = pessoa("ze@example.com")
        self.assertEqual(servicos.aceitar_convite(convite, ze).papel, Membro.Papel.MEMBRO)

        outro = servicos.convidar(self.organizacao, "lu@example.com", por=self.ana)
        bia = membro(self.organizacao, "bia@example.com")
        self.client.force_login(bia)
        self.assertNotContains(self.client.get(self.url), outro.chave)
        self.assertEqual(self.client.post(reverse("alterar_convite", args=[self.slug, outro.pk])).status_code, 403)
