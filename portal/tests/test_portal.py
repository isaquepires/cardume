"""The client portal: coming in by a link, what each contact sees and what stays with the team, the conversation, the
requests, the emails and who may do what."""

import re
from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation

from arquivos import servicos as arquivos
from contatos import servicos as contatos
from contatos.models import Contato
from modelos.kits import KITS
from modulos import registro
from organizacoes.models import Logo, RegistroDeAuditoria
from portal import novidades, servicos
from portal.models import Acesso, Entrada, Novidade, Portal, Publicacao, Recado
from trabalho import servicos as trabalho
from trabalho.models import Card, Evento
from trabalho.tests.fabrica import fluxo, membro, organizacao_com_admin


def ligar(organizacao, **outros):
    organizacao.estado_dos_modulos = {**organizacao.estado_dos_modulos, "portal": True, **outros}
    organizacao.save(update_fields=["estado_dos_modulos"])


@override_settings(ENDERECO_DO_SITE="https://cardume.example")
class ComPortal(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        ligar(self.organizacao)
        self.bia = membro(self.organizacao, "bia@example.com", nome="Bia Lima")
        self.fluxo = fluxo(self.organizacao, self.ana, "Produção", colunas=("Briefing", "Criação", "Cobrança em atraso"))
        self.entrada_do_fluxo, self.criacao, self.cobranca = self.fluxo.colunas.order_by("ordem")
        self.padaria = contatos.criar_contato(self.organizacao, {"tipo": "empresa", "nome": "Padaria Pão Quente"})
        self.marta = self.pessoa("Marta Lopes", "marta@example.com", self.padaria)
        self.card = trabalho.criar_card(
            self.organizacao, "Site da padaria (cliente difícil)", self.ana, coluna=self.entrada_do_fluxo, descricao="Margem de 40%"
        )
        contatos.vincular(self.card, self.padaria, self.ana)
        mail.outbox.clear()

    def pessoa(self, nome, email, empresa=None):
        return contatos.criar_contato(self.organizacao, {"nome": nome, "email": email, "empresa": empresa})

    def url(self, nome, *args):
        return reverse(f"portal-geral:{nome}", args=[self.organizacao.slug, *args])

    def da_equipe(self, nome, *args):
        return reverse(f"portal:{nome}", args=[self.organizacao.slug, *args])

    def acesso(self, contato=None):
        contato = contato or self.marta
        servicos.dar_acesso(contato, self.ana)
        mail.outbox.clear()
        return Acesso.objects.get(contato=contato)

    def publicar(self, card=None, **campos):
        return servicos.publicar(card or self.card, self.ana, **{"titulo": "Site novo", **campos})

    def link(self, email=-1):
        """The path of the first link of an email."""
        return re.search(r"https://cardume\.example(\S+)", mail.outbox[email].body)[1]

    def dentro(self, contato=None):
        """A browser where the contact is in."""
        acesso = Acesso.objects.filter(contato=contato or self.marta).first() or self.acesso(contato)
        chave = servicos._nova_entrada(acesso, servicos.VALIDADE).rstrip("/").rpartition("/")[2]
        navegador = Client()
        self.assertRedirects(navegador.post(self.url("entrada", chave)), self.url("inicio"))
        return navegador


class EntradaTests(ComPortal):
    def test_convite_abre_o_portal_uma_vez_so(self):
        self.client.force_login(self.ana)
        resposta = self.client.post(self.da_equipe("dar_acesso", self.marta.pk), follow=True)
        self.assertContains(resposta, "Convite do portal enviado a Marta Lopes.")
        email = mail.outbox[-1]
        self.assertEqual(email.to, ["marta@example.com"])
        self.assertIn("Agência Maré", email.from_email)
        self.assertIn("Ana Souza deu a você acesso", email.body)
        link, visitante = self.link(), Client()
        # a mail filter opening the link does not use it up
        self.assertContains(visitante.get(link), "Olá, Marta Lopes")
        self.assertRedirects(visitante.get(self.url("inicio")), self.url("entrar"))
        self.assertRedirects(visitante.post(link), self.url("inicio"))
        self.assertContains(visitante.get(self.url("inicio")), "Olá, Marta Lopes")
        outro = Client()
        self.assertContains(outro.get(link), "Este link não vale mais", status_code=410)
        self.assertContains(outro.post(link), "Este link não vale mais", status_code=410)
        # whoever is already in is not stopped by an old email
        self.assertRedirects(visitante.get(link), self.url("inicio"))
        self.assertIsNotNone(Acesso.objects.get().entrou_em)
        self.assertNotIn(link.rstrip("/").rpartition("/")[2], str(list(Entrada.objects.values())))

    def test_pedir_o_link_nao_diz_quem_tem_acesso(self):
        self.acesso()
        com = self.client.post(self.url("entrar"), {"email": " MARTA@example.com "})
        self.assertEqual(len(mail.outbox), 1)
        sem = self.client.post(self.url("entrar"), {"email": "outra@example.com"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual((com.status_code, com["Location"]), (sem.status_code, sem["Location"]))
        self.assertContains(self.client.get(com["Location"]), "Se esse endereço tem acesso")
        self.assertRedirects(self.client.post(self.link()), self.url("inicio"))
        self.assertRedirects(self.client.get(self.url("entrar")), self.url("inicio"))

    def test_link_no_idioma_da_pagina(self):
        self.acesso()
        self.client.cookies["django_language"] = "en"
        self.client.post(self.url("entrar"), {"email": "marta@example.com"})
        self.assertEqual(mail.outbox[0].subject, "Your link to sign in to the Agência Maré portal")

    def test_link_so_sai_depois_da_resposta(self):
        self.acesso()
        with mock.patch("portal.views_do_portal.RespondeAntes.close"):
            self.client.post(self.url("entrar"), {"email": "marta@example.com"})
        self.assertEqual(mail.outbox, [])

    def test_link_volta_ao_assunto_do_email(self):
        self.publicar()
        self.acesso()
        resposta = self.client.get(self.url("assunto", self.card.numero))
        self.assertRedirects(resposta, self.url("entrar") + f"?assunto={self.card.numero}")
        self.assertContains(self.client.get(resposta["Location"]), f'name="assunto" value="{self.card.numero}"')
        self.client.post(self.url("entrar"), {"email": "marta@example.com", "assunto": self.card.numero})
        self.assertRedirects(self.client.post(self.link()), self.url("assunto", self.card.numero))
        self.assertEqual(Client().get(self.url("entrar") + "?assunto=//example.org").status_code, 200)

    def test_links_por_hora_e_vencidos(self):
        acesso = self.acesso()
        for _vez in range(servicos.ENTRADAS_POR_HORA + 2):
            self.client.post(self.url("entrar"), {"email": "marta@example.com"})
        self.assertEqual(len(mail.outbox), servicos.ENTRADAS_POR_HORA)
        acesso.entradas.update(vence_em=timezone.now() - timedelta(seconds=1))
        self.assertContains(self.client.post(self.link()), "Este link não vale mais", status_code=410)
        servicos.rodada()
        self.assertFalse(Entrada.objects.exists())

    def test_email_que_nao_sai(self):
        self.client.force_login(self.ana)
        with mock.patch("portal.servicos.EmailMessage.send", side_effect=OSError), self.assertLogs("cardume.portal", "ERROR"):
            resposta = self.client.post(self.da_equipe("dar_acesso", self.marta.pk), follow=True)
            self.assertContains(resposta, "o e-mail com o convite não saiu")
            self.assertEqual(Client().post(self.url("entrar"), {"email": "marta@example.com"}).status_code, 302)
        self.assertTrue(Acesso.objects.filter(contato=self.marta).exists())

    def test_sair_e_perder_o_acesso(self):
        dentro, outro = self.dentro(), self.dentro()
        self.assertRedirects(dentro.post(self.url("sair")), self.url("entrar"))
        self.assertRedirects(dentro.get(self.url("inicio")), self.url("entrar"))
        dentro.post(self.url("sair"))  # nothing left to forget
        self.assertEqual(outro.get(self.url("inicio")).status_code, 200)
        self.client.force_login(self.ana)
        self.client.post(self.da_equipe("tirar_acesso", self.marta.pk))
        self.assertRedirects(outro.get(self.url("inicio")), self.url("entrar"))
        # given again, the old session does not come back
        self.acesso()
        self.assertRedirects(outro.get(self.url("inicio")), self.url("entrar"))
        servicos.tirar_acesso(self.padaria, self.ana)
        acoes = RegistroDeAuditoria.objects.filter(acao__startswith="portal").values_list("acao", flat=True)
        self.assertCountEqual(acoes, ["portal_acesso_dado", "portal_acesso_dado", "portal_acesso_tirado"])

    def test_mudar_o_email_do_contato_para_o_acesso(self):
        dentro = self.dentro()
        contatos.alterar_contato(self.marta, {"nome": "Marta Lopes", "email": "outra@example.com"})
        self.assertRedirects(dentro.get(self.url("inicio")), self.url("entrar"))
        for email in ("outra@example.com", "marta@example.com"):
            Client().post(self.url("entrar"), {"email": email})
        self.assertEqual(mail.outbox, [])
        self.client.force_login(self.ana)
        pagina = self.client.get(reverse("contatos:contato", args=[self.organizacao.slug, self.marta.pk]))
        self.assertContains(pagina, "O acesso foi dado a marta@example.com e parou")
        self.assertContains(self.client.get(self.da_equipe("configurar")), "o e-mail do contato mudou")
        # someone else has that address now
        nova = self.pessoa("Marta Nova", "marta@example.com")
        servicos.dar_acesso(nova, self.ana)
        self.assertFalse(Acesso.objects.filter(contato=self.marta).exists())
        servicos.dar_acesso(self.marta, self.ana)
        self.assertEqual(Acesso.objects.get(contato=self.marta).email, "outra@example.com")
        contatos.alterar_contato(self.marta, {"nome": "Marta Lopes", "email": "m@example.com"})
        servicos.dar_acesso(Contato.objects.get(pk=self.marta.pk), self.ana)
        self.assertEqual(Acesso.objects.get(contato=self.marta).email, "m@example.com")

    def test_um_email_um_acesso(self):
        self.acesso()
        self.client.force_login(self.ana)
        gemea = self.pessoa("Gêmea", "Marta@Example.com")
        resposta = self.client.post(self.da_equipe("dar_acesso", gemea.pk), follow=True)
        self.assertContains(resposta, "Outro contato já entra no portal com este e-mail: Marta Lopes.")
        with self.assertRaises(ValidationError):
            servicos.dar_acesso(self.padaria, self.ana)

    def test_membro_e_contato_sao_coisas_diferentes(self):
        self.client.force_login(self.ana)
        self.assertRedirects(self.client.get(self.url("inicio")), self.url("entrar"))
        dentro = self.dentro()
        painel = reverse("trabalho:painel", args=[self.organizacao.slug])
        self.assertIn("/contas/login/", dentro.get(painel)["Location"])
        # both in the same browser, each in its own place
        dentro.force_login(self.ana)
        self.assertEqual(dentro.get(painel).status_code, 200)

    def test_cada_organizacao_tem_o_seu(self):
        outra, _dono = organizacao_com_admin("Outra", "dono@example.org")
        self.assertEqual(self.client.get(reverse("portal-geral:entrar", args=[outra.slug])).status_code, 404)
        ligar(outra)
        dentro = self.dentro()
        inicio = reverse("portal-geral:inicio", args=[outra.slug])
        self.assertRedirects(dentro.get(inicio), reverse("portal-geral:entrar", args=[outra.slug]))
        ligar(self.organizacao, portal=False)
        self.assertEqual(dentro.get(self.url("inicio")).status_code, 404)
        self.assertEqual(self.client.get(reverse("portal-geral:raiz")).status_code, 404)

    @override_settings(DOMINIOS_PROPRIOS=True, HOSTS_DA_INSTALACAO=["testserver"], ALLOWED_HOSTS=["*"])
    def test_dominio_proprio(self):
        self.organizacao.dominio = "projetos.mare.example"
        self.organizacao.save()
        outra, _dono = organizacao_com_admin("Outra", "dono@example.org")
        ligar(outra)
        raiz = reverse("portal-geral:raiz")
        self.assertRedirects(
            self.client.get(raiz, headers={"host": "projetos.mare.example"}), self.url("inicio"), fetch_redirect_response=False
        )
        de_fora = reverse("portal-geral:entrar", args=[outra.slug])
        self.assertEqual(self.client.get(de_fora, headers={"host": "projetos.mare.example"}).status_code, 404)
        self.assertEqual(servicos.endereco_do_portal(self.organizacao), "https://projetos.mare.example" + self.url("inicio"))

    def test_marca_e_logo(self):
        self.assertContains(self.client.get(self.url("entrar")), "Portal de Agência Maré")
        self.assertNotContains(self.client.get(self.url("entrar")), "Minhas tarefas")
        Logo.objects.create(organizacao=self.organizacao, conteudo=b"\x89PNG\r\n\x1a\nx", tipo="image/png")
        self.organizacao.versao_do_logo = 2
        self.organizacao.save()
        self.assertContains(self.client.get(self.url("entrar")), self.url("logo", 2))
        self.assertEqual(self.client.get(self.url("logo", 2))["Content-Type"], "image/png")
        self.assertRedirects(self.client.get(self.url("logo", 1)), self.url("logo", 2))


class OQueApareceTests(ComPortal):
    def test_so_o_que_a_equipe_escolheu(self):
        trabalho.comentar(self.card, self.ana, "Cobrar mais caro")
        trabalho.criar_tarefa(self.organizacao, "Refazer o contrato", self.ana, card=self.card)
        arquivos.enviar(self.organizacao, SimpleUploadedFile("interno.txt", b"x"), self.ana, card=self.card)
        dentro = self.dentro()
        self.assertContains(dentro.get(self.url("inicio")), "Nada em andamento agora")
        self.assertEqual(dentro.get(self.url("assunto", self.card.numero)).status_code, 404)
        self.publicar(texto="Seu site, do layout à publicação.")
        trabalho.editar_card(self.card, self.ana, prazo=timezone.localdate() + timedelta(days=3))
        trabalho.mover_card(self.card.vinculos.get(), self.cobranca, self.ana)
        for pagina in (dentro.get(self.url("inicio")), dentro.get(self.url("assunto", self.card.numero))):
            self.assertContains(pagina, "Site novo")
            self.assertContains(pagina, "Em andamento")
            for segredo in ("difícil", "Margem", "Cobrar", "contrato", "interno.txt", "Cobrança", "previsto para", "Briefing"):
                self.assertNotContains(pagina, segredo)
        self.assertContains(pagina, "Seu site, do layout à publicação.")

    def test_etapa_e_prazo_quando_a_equipe_quer(self):
        trabalho.editar_card(self.card, self.ana, prazo=timezone.localdate() + timedelta(days=3))
        vinculo = self.card.vinculos.get()
        trabalho.mover_card(vinculo, self.criacao, self.ana)
        trabalho.mover_card(vinculo, self.entrada_do_fluxo, self.ana)
        self.publicar(fluxo=self.fluxo, mostrar_prazo=True)
        dentro = self.dentro()
        pagina = dentro.get(self.url("assunto", self.card.numero))
        self.assertContains(pagina, "Briefing")
        self.assertContains(pagina, "previsto para")
        self.assertNotContains(pagina, "Criação")  # it was there before the card was published
        trabalho.mover_card(vinculo, self.criacao, self.ana)
        self.assertContains(dentro.get(self.url("assunto", self.card.numero)), "Etapa: <strong>Criação</strong>")
        # another flow's moves are not the client's news
        cobranca = fluxo(self.organizacao, self.ana, "Financeiro", colunas=("A cobrar", "Pago"))
        outro = trabalho.vincular_card(self.card, cobranca.colunas.first(), self.ana)
        trabalho.mover_card(outro, cobranca.colunas.last(), self.ana)
        trabalho.alterar_status(self.card, Card.Status.FINALIZADO, self.ana)
        pagina = dentro.get(self.url("assunto", self.card.numero))
        self.assertContains(pagina, "Concluído")
        self.assertNotContains(pagina, "Pago")
        self.assertNotContains(pagina, "previsto para")
        self.assertContains(dentro.get(self.url("inicio")), "1 encerrado")

    def test_quem_ve(self):
        self.publicar()
        renato = self.pessoa("Renato", "renato@example.com")
        self.assertEqual(self.dentro(renato).get(self.url("assunto", self.card.numero)).status_code, 404)
        contatos.vincular(self.card, renato, self.ana)
        self.assertEqual(self.dentro(renato).get(self.url("assunto", self.card.numero)).status_code, 200)
        self.assertEqual(self.dentro().get(self.url("assunto", self.card.numero)).status_code, 200)
        contatos.desvincular(self.card, self.padaria, self.ana)
        self.assertEqual(self.dentro().get(self.url("assunto", self.card.numero)).status_code, 404)
        servicos.tirar_do_portal(self.card, self.ana)
        servicos.tirar_do_portal(self.card, self.ana)
        self.assertEqual(self.dentro(renato).get(self.url("assunto", self.card.numero)).status_code, 404)
        linhas = [evento.frase_do_modulo for evento in self.card.eventos.filter(tipo=Evento.Tipo.MODULO)]
        self.assertCountEqual(linhas, [servicos.PUBLICOU, servicos.TIROU])

    def test_card_de_outra_organizacao_com_o_mesmo_numero(self):
        outra, dono = organizacao_com_admin("Outra", "dono@example.org")
        alheio = trabalho.criar_card(outra, "Alheio", dono)
        self.assertEqual(alheio.numero, self.card.numero)
        servicos.publicar(alheio, dono, titulo="Alheio")
        self.publicar()
        self.assertNotContains(self.dentro().get(self.url("assunto", alheio.numero)), "Alheio")

    def test_em_ingles(self):
        self.publicar()
        dentro = self.dentro()
        dentro.cookies["django_language"] = "en"
        self.assertContains(dentro.get(self.url("inicio")), "In progress")
        self.assertEqual(Acesso.objects.get().idioma, "en")


class ConversaTests(ComPortal):
    def setUp(self):
        super().setUp()
        self.publicar()
        self.numero = self.card.numero

    def test_equipe_escreve_e_o_contato_responde(self):
        arquivo = arquivos.enviar(self.organizacao, SimpleUploadedFile("layout.pdf", b"pdf"), self.ana, card=self.card)
        interno = arquivos.enviar(self.organizacao, SimpleUploadedFile("custos.xls", b"xls"), self.ana, card=self.card)
        self.client.force_login(self.bia)
        pagina = self.da_equipe("card", self.numero)
        resposta = self.client.post(pagina, {"acao": "escrever", "texto": "Veja o layout.", "arquivos": [arquivo.pk]}, follow=True)
        self.assertContains(resposta, "Mensagem enviada ao portal.")
        self.card.equipe.add(membro(self.organizacao, "caio@example.com", papel="convidado"))
        dentro = self.dentro()
        visto = dentro.get(self.url("assunto", self.numero))
        self.assertContains(visto, "Veja o layout.")
        self.assertContains(visto, "Bia Lima")
        baixado = dentro.get(self.url("arquivo", self.numero, arquivo.pk))
        self.assertEqual(baixado.content, b"pdf")
        self.assertIn("attachment", baixado["Content-Disposition"])
        self.assertEqual(dentro.get(self.url("arquivo", self.numero, interno.pk)).status_code, 404)

        with self.captureOnCommitCallbacks(execute=True):
            resposta = dentro.post(
                self.url("assunto", self.numero),
                {"texto": "Adorei!", "arquivos": [SimpleUploadedFile("foto.jpg", b"jpg"), SimpleUploadedFile("logo.png", b"png")]},
                follow=True,
            )
        self.assertContains(resposta, "Você")
        recado = Recado.objects.get(da_equipe=False)
        self.assertEqual((recado.texto, recado.contato, recado.arquivos.count()), ("Adorei!", self.marta, 2))
        self.assertEqual(self.card.arquivos.count(), 4)
        pagina = self.client.get(pagina)
        self.assertContains(pagina, "Adorei!")
        self.assertContains(pagina, "foto.jpg")
        painel = self.client.get(reverse("trabalho:card", args=[self.organizacao.slug, self.numero]))
        self.assertContains(painel, "esperando resposta")
        self.assertContains(painel, "Publicado para Marta Lopes")
        self.assertContains(painel, "recebeu mensagens pelo portal do cliente.")
        # Ana created the card; Caio, a guest on its team, cannot open the portal's page
        self.assertEqual(self.ana.pk, self.notificacoes("portal.recado").get().destinatario_id)

    def notificacoes(self, tipo):
        from notificacoes.models import Notificacao

        return Notificacao.objects.filter(tipo=tipo)

    def test_o_que_nao_passa(self):
        acesso = self.acesso()
        dentro, url = self.dentro(), self.url("assunto", self.numero)
        self.assertContains(dentro.post(url, {"texto": "  "}), "Escreva a mensagem ou escolha um arquivo.")
        muitos = [SimpleUploadedFile(f"{n}.txt", b"x") for n in range(servicos.ARQUIVOS_POR_RECADO + 1)]
        self.assertContains(dentro.post(url, {"arquivos": muitos}), "Mande até 5 arquivos por vez.")
        with override_settings(ARQUIVOS_TAMANHO_MAXIMO_MB=0):
            self.assertContains(dentro.post(url, {"arquivos": [SimpleUploadedFile("x.txt", b"x")]}), "tamanho máximo")
        with override_settings(ARQUIVOS_COTA_MB=0):
            resposta = dentro.post(url, {"texto": "Oi", "arquivos": [SimpleUploadedFile("x.txt", b"x")]})
            self.assertContains(resposta, "Não deu para receber os arquivos agora.")
            self.assertNotContains(resposta, "livres")
        self.assertFalse(Recado.objects.exists())
        Recado.objects.bulk_create(
            Recado(card=self.card, da_equipe=False, contato=self.marta, texto="Oi") for _vez in range(servicos.RECADOS_POR_HORA)
        )
        self.assertContains(dentro.post(url, {"texto": "Mais uma"}), "Você já mandou muitas mensagens")
        Portal.objects.create(organizacao=self.organizacao, coluna=self.entrada_do_fluxo)
        with self.assertRaises(ValidationError):
            servicos.pedir(acesso, servicos.portal_de(self.organizacao), "Outro", "x")

    def test_equipe_so_escreve_no_que_esta_no_portal(self):
        outro = trabalho.criar_card(self.organizacao, "Outro", self.ana)
        do_outro = arquivos.enviar(self.organizacao, SimpleUploadedFile("x.txt", b"x"), self.ana, card=outro)
        for card, texto, anexos in ((outro, "Oi", ()), (self.card, " ", ()), (self.card, "Oi", [do_outro])):
            with self.assertRaises(ValidationError):
                servicos.escrever(card, self.ana, texto, anexos)
        self.client.force_login(self.ana)
        resposta = self.client.post(self.da_equipe("card", self.numero), {"acao": "escrever", "texto": " "})
        self.assertContains(resposta, "Escreva a mensagem ou escolha um arquivo.")

    def test_apagar_mensagem(self):
        dela, da_ana = servicos.escrever(self.card, self.bia, "Errei"), servicos.escrever(self.card, self.ana, "Oi")
        servicos.responder(self.acesso(), self.card, "Do contato")
        do_contato = Recado.objects.get(da_equipe=False)
        self.client.force_login(self.bia)
        self.assertEqual(self.client.post(self.da_equipe("apagar_recado", da_ana.pk)).status_code, 403)
        self.assertRedirects(self.client.post(self.da_equipe("apagar_recado", dela.pk)), self.da_equipe("card", self.numero))
        self.client.force_login(self.ana)
        self.client.post(self.da_equipe("apagar_recado", do_contato.pk))
        self.assertEqual(list(Recado.objects.all()), [da_ana])

    def test_contato_apagado_deixa_a_conversa(self):
        servicos.responder(self.acesso(), self.card, "Meu CPF é 123")
        contatos.apagar_contato(self.marta, por=self.ana)
        self.assertFalse(Acesso.objects.exists())
        self.client.force_login(self.ana)
        self.assertContains(self.client.get(self.da_equipe("card", self.numero)), "Um contato apagado")

    def test_linha_do_tempo_nao_enche(self):
        for vez in range(3):
            servicos.escrever(self.card, self.ana, f"Parte {vez}")
        self.assertEqual(self.card.eventos.filter(dados__frase=servicos.ESCREVEU).count(), 1)
        self.card.eventos.filter(dados__frase=servicos.ESCREVEU).update(quando=timezone.now() - timedelta(hours=2))
        servicos.escrever(self.card, self.ana, "Mais tarde")
        self.assertEqual(self.card.eventos.filter(dados__frase=servicos.ESCREVEU).count(), 2)


class PedidoTests(ComPortal):
    def test_pedido_vira_card_publicado(self):
        dentro = self.dentro()
        self.assertEqual(dentro.get(self.url("pedido")).status_code, 404)
        self.assertNotContains(dentro.get(self.url("inicio")), "Fazer um pedido")
        self.client.force_login(self.ana)
        dados = {"boas_vindas": "Bem-vinda!", "coluna": self.entrada_do_fluxo.pk, "lider": self.bia.pk}
        self.assertRedirects(self.client.post(self.da_equipe("configurar"), dados), self.da_equipe("configurar"))
        self.assertContains(dentro.get(self.url("inicio")), "Bem-vinda!")
        self.assertEqual(dentro.get(self.url("pedido")).status_code, 200)
        self.assertContains(dentro.post(self.url("pedido"), {"titulo": "", "texto": "x"}), "errorlist")
        with self.captureOnCommitCallbacks(execute=True):
            resposta = dentro.post(
                self.url("pedido"),
                {"titulo": "Cardápio de Natal", "texto": "Para o dia 10.", "arquivos": SimpleUploadedFile("lista.txt", b"x")},
                follow=True,
            )
        card = Card.objects.latest("pk")
        self.assertRedirects(resposta, self.url("assunto", card.numero))
        self.assertContains(resposta, "Para o dia 10.")
        self.assertContains(resposta, "lista.txt")
        self.assertNotContains(resposta, "Briefing")
        self.assertNotContains(resposta, "Começou a aparecer")
        self.assertEqual((card.titulo, card.descricao, card.lider, card.criado_por), ("Cardápio de Natal", "Para o dia 10.", self.bia, None))
        self.assertEqual(card.vinculos.get().coluna, self.entrada_do_fluxo)
        self.assertEqual(list(card.contatos.all()), [self.marta])
        # the team's own name for it stays with the team
        trabalho.editar_card(card, self.bia, titulo="Marta de novo...")
        self.assertNotContains(dentro.get(self.url("assunto", card.numero)), "de novo")
        from notificacoes.models import Notificacao

        self.assertEqual(Notificacao.objects.get(tipo="portal.pedido").destinatario, self.bia)

    def test_etapa_dos_pedidos_e_falta_de_coluna(self):
        portal = Portal.objects.create(organizacao=self.organizacao, coluna=self.entrada_do_fluxo, mostrar_etapa=True)
        acesso = self.acesso()
        card = servicos.pedir(acesso, portal, "Pedido", "Texto")
        self.assertContains(self.dentro().get(self.url("assunto", card.numero)), "Briefing")
        for titulo in (" ", "\x00"):
            with self.assertRaises(ValidationError):
                servicos.pedir(acesso, portal, titulo, "Texto")
        portal.coluna = None
        with self.assertRaises(ValidationError):
            servicos.pedir(acesso, portal, "Pedido", "Texto")
        with mock.patch("portal.servicos.pedir", side_effect=ValidationError("Não deu.")):
            self.assertContains(self.dentro().post(self.url("pedido"), {"titulo": "a", "texto": "b"}), "Não deu.")

    def test_modelo_de_fluxo_leva_a_coluna(self):
        self.assertIsNone(servicos.exportar_fluxo(self.fluxo))
        portal = Portal.objects.create(organizacao=self.organizacao, coluna=self.criacao)
        dados = servicos.exportar_fluxo(self.fluxo)
        self.assertEqual(dados, {"coluna": 1})
        novo = fluxo(self.organizacao, self.ana, "Novo")
        servicos.importar_fluxo(novo, dados, self.ana)
        portal.refresh_from_db()
        self.assertEqual(portal.coluna, self.criacao)
        portal.delete()
        servicos.importar_fluxo(novo, {"coluna": 99}, self.ana)
        servicos.importar_fluxo(novo, dados, self.ana)
        self.assertEqual(Portal.objects.get().coluna.fluxo, novo)

    def test_kits_ligam_o_portal(self):
        self.assertEqual({kit.chave for kit in KITS if "portal" in kit.modulos}, {"agencia", "atendimento"})


class AvisosTests(ComPortal):
    def rodada(self):
        Novidade.objects.update(criada_em=timezone.now() - servicos.ESPERA_DO_AVISO)
        return servicos.rodada()

    def test_um_email_com_tudo(self):
        self.acesso()
        self.publicar()
        servicos.escrever(self.card, self.ana, "Layout pronto.")
        self.assertEqual(servicos.rodada(), 0)  # it waits a little
        self.assertEqual(self.rodada(), 1)
        email = mail.outbox[0]
        self.assertEqual((email.to, email.subject), (["marta@example.com"], "2 novidades no portal de Agência Maré"))
        self.assertIn("“Site novo” agora aparece no portal.", email.body)
        self.assertIn("Ana Souza escreveu em “Site novo”:\nLayout pronto.", email.body)
        self.assertIn(f"https://cardume.example{self.url('assunto', self.card.numero)}", email.body)
        self.assertNotIn("difícil", email.body)
        self.assertEqual(self.rodada(), 0)

    def test_so_arquivos_e_quem_saiu_da_equipe(self):
        self.acesso()
        self.publicar()
        Novidade.objects.all().delete()
        arquivo = arquivos.enviar(self.organizacao, SimpleUploadedFile("layout.pdf", b"pdf"), self.bia, card=self.card)
        servicos.escrever(self.card, self.bia, "", [arquivo])
        self.bia.delete()
        self.rodada()
        self.assertIn("Agência Maré escreveu em “Site novo”:\nlayout.pdf", mail.outbox[0].body)
        self.assertContains(self.dentro().get(self.url("inicio")), "layout.pdf")

    def test_quem_nao_recebe(self):
        acesso = self.acesso()
        self.publicar()
        servicos.escrever(self.card, self.ana, "Oi")
        servicos.tirar_do_portal(self.card, self.ana)
        self.assertEqual(Novidade.objects.count(), 0)
        self.publicar()
        contatos.desvincular(self.card, self.padaria, self.ana)
        self.assertEqual(self.rodada(), 0)
        contatos.vincular(self.card, self.padaria, self.ana)
        servicos.escrever(self.card, self.ana, "Oi")
        ligar(self.organizacao, portal=False)
        self.assertEqual(self.rodada(), 0)
        ligar(self.organizacao)
        servicos.escolher_avisos(acesso, False)
        servicos.escrever(self.card, self.ana, "Oi")
        self.assertEqual((Novidade.objects.count(), mail.outbox), (0, []))

    def test_parar_pelo_link_do_email(self):
        self.acesso()
        self.publicar()
        self.rodada()
        parar = re.findall(r"https://cardume\.example(\S+)", mail.outbox[0].body)[-1]
        self.assertContains(self.client.get(parar), "Parar de receber")
        self.assertTrue(Acesso.objects.get().avisos)
        self.assertContains(self.client.post(parar), "Pronto.")
        self.assertFalse(Acesso.objects.get().avisos)
        self.assertEqual(self.client.get(self.url("avisos", "inventado")).status_code, 404)
        self.client.force_login(self.ana)
        pagina = self.client.get(reverse("contatos:contato", args=[self.organizacao.slug, self.marta.pk]))
        self.assertContains(pagina, "Não quer receber as novidades")
        dentro = self.dentro()
        for escolha in ("sim", "nao"):
            self.assertRedirects(dentro.post(self.url("escolher_avisos"), {"avisos": escolha}), self.url("inicio"))
            self.assertEqual(Acesso.objects.get().avisos, escolha == "sim")

    def test_servidor_de_email_fora(self):
        self.acesso()
        self.publicar()
        with mock.patch("portal.servicos.EmailMessage.send", side_effect=OSError), self.assertLogs("cardume.portal", "ERROR"):
            self.assertEqual(self.rodada(), 0)
            self.assertEqual(Novidade.objects.get().tentativas, 1)
            Novidade.objects.update(tentativas=servicos.TENTATIVAS - 1)
            self.rodada()
        self.assertFalse(Novidade.objects.exists())

    def test_no_idioma_da_pessoa(self):
        acesso = self.acesso()
        acesso.idioma = "en"
        acesso.save()
        self.publicar()
        self.rodada()
        self.assertEqual(mail.outbox[0].subject, "1 update on the Agência Maré portal")


class EquipeTests(ComPortal):
    def test_publicar_pela_pagina(self):
        self.client.force_login(self.bia)
        pagina = self.da_equipe("card", self.card.numero)
        painel = reverse("trabalho:card", args=[self.organizacao.slug, self.card.numero])
        self.assertContains(self.client.get(painel), "Publicar no portal")
        self.assertContains(self.client.get(pagina), "Quem vai ver")
        self.assertContains(self.client.post(pagina, {"acao": "publicar", "titulo": ""}), "errorlist")
        dados = {"acao": "publicar", "titulo": "Site novo", "texto": "Oi", "fluxo": self.fluxo.pk, "mostrar_prazo": "on"}
        self.assertContains(self.client.post(pagina, dados, follow=True), "Card publicado no portal do cliente.")
        self.assertContains(self.client.get(painel), "nenhum contato do card tem acesso")
        self.assertContains(self.client.post(pagina, {**dados, "titulo": "Site"}, follow=True), "O que aparece no portal foi salvo.")
        publicacao = Publicacao.objects.get()
        self.assertEqual((publicacao.titulo, publicacao.fluxo, publicacao.mostrar_prazo, publicacao.publicada_por), ("Site", self.fluxo, True, self.bia))
        self.assertRedirects(self.client.post(self.da_equipe("tirar", self.card.numero)), pagina)
        self.assertContains(self.client.get(pagina), "Publicar no portal")
        with self.assertRaises(ValidationError):
            self.publicar(titulo=" ")
        with self.assertRaises(ValidationError):
            self.publicar(fluxo=fluxo(self.organizacao, self.ana, "Outro"))
        with mock.patch("portal.servicos.publicar", side_effect=ValidationError("Não deu.")):
            self.assertContains(self.client.post(pagina, dados), "Não deu.")

    def test_etapa_de_um_fluxo_que_o_membro_nao_ve(self):
        privado = fluxo(self.organizacao, self.ana, "Diretoria", privado=True)
        trabalho.vincular_card(self.card, privado.colunas.first(), self.ana)
        self.publicar(fluxo=privado)
        self.client.force_login(self.bia)
        pagina = self.da_equipe("card", self.card.numero)
        self.assertContains(self.client.get(pagina), "um fluxo que você não vê")
        self.assertNotContains(self.client.get(pagina), "Diretoria")
        self.client.post(pagina, {"acao": "publicar", "titulo": "Outro título"})
        self.assertEqual(Publicacao.objects.get().fluxo, privado)

    def test_permissoes(self):
        caio = membro(self.organizacao, "caio@example.com", papel="convidado")
        self.card.equipe.add(caio)
        self.client.force_login(caio)
        painel = reverse("trabalho:card", args=[self.organizacao.slug, self.card.numero])
        self.assertNotContains(self.client.get(painel), "Portal do cliente")
        self.assertEqual(self.client.get(self.da_equipe("card", self.card.numero)).status_code, 403)
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(self.da_equipe("configurar")).status_code, 403)
        for acao in ("dar_acesso", "tirar_acesso"):
            self.assertEqual(self.client.post(self.da_equipe(acao, self.marta.pk)).status_code, 403)
        self.assertContains(self.client.get(self.da_equipe("card", self.card.numero)), "Quem administra a organização dá o acesso")

    def test_so_ver(self):
        from organizacoes.models import Membro, Perfil

        perfil = Perfil.objects.create(organizacao=self.organizacao, nome="Leitura", permissoes=["portal.ver", "portal.acessos", "organizacao.ver_tudo"])
        dora = membro(self.organizacao, "dora@example.com")
        Membro.objects.filter(usuario=dora).update(papel=Membro.Papel.PERSONALIZADO, perfil=perfil)
        self.client.force_login(dora)
        pagina = self.da_equipe("card", self.card.numero)
        self.assertContains(self.client.get(pagina), "O card não está no portal.")
        self.assertContains(self.client.get(reverse("trabalho:card", args=[self.organizacao.slug, self.card.numero])), "O card não está no portal.")
        self.publicar(texto="Texto público")
        self.assertContains(self.client.get(pagina), "Texto público")
        self.assertEqual(self.client.post(pagina, {"acao": "escrever", "texto": "Oi"}).status_code, 403)
        # to give access one must also see the contacts
        self.assertEqual(self.client.post(self.da_equipe("dar_acesso", self.marta.pk)).status_code, 403)

    def test_card_secreto_continua_secreto_para_a_equipe(self):
        trabalho.editar_card(self.card, self.ana, secreto=True)
        self.publicar()
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(self.da_equipe("card", self.card.numero)).status_code, 404)
        self.assertEqual(self.client.post(self.da_equipe("tirar", self.card.numero)).status_code, 404)

    def test_acesso_pela_pagina_do_card(self):
        self.pessoa("Sem e-mail", "", self.padaria)
        self.client.force_login(self.ana)
        pagina = self.da_equipe("card", self.card.numero)
        self.assertContains(self.client.get(pagina), "sem e-mail, não entra no portal")
        self.assertEqual([p["contato"].nome for p in servicos.quem_ve(self.card)], ["Marta Lopes", "Sem e-mail"])
        resposta = self.client.post(self.da_equipe("dar_acesso", self.marta.pk), {"voltar": pagina})
        self.assertRedirects(resposta, pagina)
        self.assertContains(self.client.get(pagina), "tem acesso")
        resposta = self.client.post(self.da_equipe("dar_acesso", self.marta.pk), {"voltar": "https://example.org/"})
        self.assertRedirects(resposta, reverse("contatos:contato", args=[self.organizacao.slug, self.marta.pk]))
        self.assertEqual(Entrada.objects.filter(convite=True).count(), 1)
        self.assertContains(self.client.get(self.da_equipe("configurar")), "ainda não entrou")
        self.assertContains(self.client.get(reverse("configuracoes", args=[self.organizacao.slug])), "Configurar o portal")

    def test_dados_pessoais(self):
        self.publicar()
        self.assertIsNone(servicos.dados_do_contato(None, self.marta))
        acesso = self.acesso()
        servicos.responder(acesso, self.card, "Oi", [SimpleUploadedFile("foto.jpg", b"x")])
        servicos.escrever(self.card, self.bia, "Olá, Marta")
        dados = contatos.exportar_contato(self.marta, por=self.ana)["portal_do_cliente"]
        self.assertEqual(dados["acesso"]["email"], "marta@example.com")
        self.assertEqual([(r["mensagem"], r["arquivos"]) for r in dados["recados"]], [("Oi", ["foto.jpg"])])
        da_bia = registro.dados_pessoais(self.bia, [self.organizacao.pk])["portal"]
        self.assertEqual([recado["mensagem"] for recado in da_bia], ["Olá, Marta"])

    def test_textos_do_modulo_nos_dois_idiomas(self):
        self.assertEqual(novidades.listar([]), [])
        self.assertEqual(str(Publicacao(titulo="Site")), "Site")
        with translation.override("en"):
            self.assertEqual(str(novidades.SITUACOES["ativo"]), "In progress")
