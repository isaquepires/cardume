"""Emails from a card to its contacts: who may send them, what goes out, the conversation and the contact's data."""

from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from contatos import servicos
from contatos.models import Contato, Mensagem
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro
from trabalho import servicos as trabalho
from trabalho.models import Evento
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin


@override_settings(DEFAULT_FROM_EMAIL="Cardume <nao-responda@cardume.example>")
class EmailsTestes(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.slug = self.organizacao.slug
        coluna = fluxo(self.organizacao, self.ana).colunas.first()
        self.card = trabalho.criar_card(self.organizacao, "Site da padaria", self.ana, coluna=coluna)
        self.padaria = servicos.criar_contato(self.organizacao, {"nome": "Padaria Pão Quente", "email": "oi@padaria.example"})
        self.joao = servicos.criar_contato(self.organizacao, {"nome": "João", "email": "joao@padaria.example"})
        self.sem_email = servicos.criar_contato(self.organizacao, {"nome": "Sem e-mail"})
        for contato in (self.padaria, self.joao, self.sem_email):
            servicos.vincular(self.card, contato, self.ana)
        self.url = reverse("contatos:emails", args=[self.slug, self.card.numero])
        self.client.force_login(self.ana)

    def test_enviar_e_conversa(self):
        pagina = self.client.get(self.url)
        self.assertContains(pagina, 'value="Site da padaria"')
        self.assertContains(pagina, "Padaria Pão Quente &lt;oi@padaria.example&gt;")
        self.assertNotContains(pagina, "Sem e-mail")
        resposta = self.client.post(
            self.url,
            {"para": [self.padaria.pk, self.joao.pk], "assunto": "  Primeira   versão ", "corpo": "Segue o layout.", "copia": "on"},
            follow=True,
        )
        self.assertContains(resposta, "E-mail enviado.")
        email = mail.outbox[-1]
        self.assertEqual(email.subject, "Primeira versão")
        self.assertEqual(email.from_email, '"Ana Souza (Agência Maré)" <nao-responda@cardume.example>')
        self.assertIn("From: Ana Souza =?utf-8?q?=28Ag=C3=AAncia_Mar=C3=A9=29?=", email.message().as_string())
        self.assertEqual(email.to, ["João <joao@padaria.example>", "Padaria Pão Quente <oi@padaria.example>"])
        self.assertEqual((email.bcc, email.reply_to), (["ana@example.com"], ["ana@example.com"]))
        self.assertIn("Segue o layout.\n\n-- \nAna Souza\nAgência Maré", email.body)
        primeira = Mensagem.objects.get()
        self.assertTrue(primeira.message_id.endswith("@cardume.example>"))
        self.assertEqual(set(primeira.contatos.all()), {self.padaria, self.joao})
        self.assertContains(resposta, "Segue o layout.")
        self.assertContains(resposta, 'value="Re: Primeira versão"')

        linha = Evento.objects.get(card=self.card, tipo=Evento.Tipo.MODULO)
        self.assertEqual(linha.frase_do_modulo, "enviou um e-mail aos contatos: “Primeira versão”.")
        cartao = self.client.get(reverse("trabalho:card", args=[self.slug, self.card.numero]))
        self.assertContains(cartao, "1 e-mail com os contatos")
        self.assertContains(cartao, "enviou um e-mail aos contatos: “Primeira versão”.")

        self.client.post(self.url, {"para": [self.joao.pk], "assunto": "Re: Primeira versão", "corpo": "Esqueci o anexo."})
        segunda = mail.outbox[-1]
        self.assertEqual((segunda.extra_headers["In-Reply-To"], segunda.bcc), (primeira.message_id, []))
        contato = self.client.get(reverse("contatos:contato", args=[self.slug, self.joao.pk]))
        self.assertContains(contato, "Re: Primeira versão")
        empresa = self.client.get(reverse("contatos:contato", args=[self.slug, self.padaria.pk]))
        # the second email did not go to the bakery
        self.assertEqual([mensagem.assunto for mensagem in empresa.context["mensagens"]], ["Primeira versão"])

    def test_recusas(self):
        outro = servicos.criar_contato(self.organizacao, {"nome": "De fora", "email": "fora@example.com"})
        with self.assertRaisesMessage(Exception, "Escolha contatos deste card"):
            servicos.enviar_email(self.card, [outro], "Oi", "Oi", self.ana)
        with self.assertRaisesMessage(Exception, "Escolha contatos deste card"):
            servicos.enviar_email(self.card, [self.sem_email], "Oi", "Oi", self.ana)
        with self.assertRaisesMessage(Exception, "Escreva o assunto"):
            servicos.enviar_email(self.card, [self.joao], " ", "Oi", self.ana)
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=OSError):
            resposta = self.client.post(self.url, {"para": [self.joao.pk], "assunto": "Oi", "corpo": "Oi"})
        self.assertContains(resposta, "O e-mail não saiu")
        self.assertFalse(Mensagem.objects.exists())
        with mock.patch.object(servicos, "LIMITE_POR_HORA", 1):
            servicos.enviar_email(self.card, [self.joao], "Oi", "Oi", self.ana)
            with self.assertRaisesMessage(Exception, "muitos e-mails na última hora"):
                servicos.enviar_email(self.card, [self.joao], "Oi de novo", "Oi", self.ana)

    def test_quem_pode_e_dados_do_contato(self):
        servicos.enviar_email(self.card, [self.joao], "Orçamento", "Segue.", self.ana)
        convidada = membro(self.organizacao, "dora@example.com", papel=Membro.Papel.CONVIDADO)
        perfil = organizacoes.criar_perfil(self.organizacao, "Leitura", ["fluxos.ver_publicos", "contatos.ver"])
        leitora = membro(self.organizacao, "lia@example.com")
        organizacoes.alterar_papel(Membro.objects.get(usuario=leitora), f"perfil:{perfil.pk}", por=self.ana)
        self.client.force_login(leitora)
        pagina = self.client.get(self.url)
        self.assertContains(pagina, "Orçamento")
        self.assertNotContains(pagina, "Novo e-mail")
        self.assertEqual(self.client.post(self.url, {"para": [self.joao.pk], "assunto": "x", "corpo": "x"}).status_code, 403)
        self.client.force_login(convidada)
        self.assertEqual(self.client.get(self.url).status_code, 403)

        dados = servicos.exportar_contato(self.joao, por=self.ana)
        self.assertEqual([email["assunto"] for email in dados["emails"]], ["Orçamento"])
        servicos.apagar_contato(self.joao, por=self.ana)
        self.assertEqual(Mensagem.objects.get().contatos.count(), 0, "the email stays with the card")
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.url), "um contato apagado")
        self.assertFalse(Contato.objects.filter(pk=self.joao.pk).exists())
