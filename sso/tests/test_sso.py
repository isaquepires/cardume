"""Signing in with the company's account: proving the domain, the conversation with the provider, who comes in, when it
is required, and the pages."""

import base64
import contextlib
import hashlib
import io
import time
import urllib.error
from unittest import mock

import dns.exception
import dns.resolver
from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from contas.servicos import exportar_dados
from contas.sinais import conta_retomada
from organizacoes import servicos as organizacoes
from organizacoes.models import Convite, Membro, RegistroDeAuditoria
from sso import dominios, oidc, pedidos, saml, servicos, views
from sso.models import ContaDaEmpresa, Dominio, Vinculo
from sso.tests.provedor import EMISSOR, OUTRA_CHAVE, Provedor
from trabalho.tests.fabrica import membro, organizacao_com_admin

Usuario = get_user_model()
DIRETORIO = "11111111-2222-3333-4444-555555555555"


@override_settings(SSO_REDE_INTERNA=True, ACCOUNT_RATE_LIMITS=False)
class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.organizacao.estado_dos_modulos = {"sso": True}
        self.organizacao.save()
        self.slug = self.organizacao.slug
        self.dominio = Dominio.objects.create(
            organizacao=self.organizacao, nome="empresa.com.br", confirmado_em=timezone.now()
        )
        self.conta = ContaDaEmpresa.objects.create(
            organizacao=self.organizacao, tipo="oidc", emissor=EMISSOR, cliente="cardume", segredo="s3gr3do:%",
            testada_em=timezone.now(), ativa=True,
        )
        self.provedor = Provedor()
        no_ar = self.provedor.no_ar()
        no_ar.__enter__()
        self.addCleanup(no_ar.__exit__, None, None, None)
        for modulo in (oidc, saml, views):
            self.enterContext(mock.patch.object(modulo, "logger"))

    def rota(self, nome, *args):
        return reverse(f"sso:{nome}", args=[self.slug, *args])

    def mudar(self, **campos):
        ContaDaEmpresa.objects.filter(pk=self.conta.pk).update(**campos)
        self.conta.refresh_from_db()

    def entrar(self, proximo="", **volta):
        """The whole way: to the provider and back."""
        ida = self.client.get(self.rota("entrar"), {"next": proximo} if proximo else {})
        self.assertEqual(ida.status_code, 302, ida.content[:300])
        return self.client.get(self.rota("retorno"), {**self.provedor.ir(ida), **volta})

    def quem_entrou(self):
        pk = self.client.session.get("_auth_user_id")
        return Usuario.objects.get(pk=pk).email if pk else None

    def assertRecusada(self, resposta, texto):
        self.assertContains(resposta, texto, status_code=403)


class DominiosTestes(Base):
    def dns(self, *textos):
        return mock.patch("sso.dominios.textos_do_dns", return_value=list(textos))

    def test_conferir(self):
        novo = dominios.adicionar(self.organizacao, " @Filial.com.br. ", self.ana)
        self.assertEqual((novo.nome, novo.registro_dns), ("filial.com.br", "_cardume.filial.com.br"))
        with self.dns("outra coisa"), self.assertRaisesMessage(ValidationError, "_cardume.filial.com.br"):
            dominios.conferir(novo, self.ana)
        with self.dns("outra coisa", novo.texto_dns):
            dominios.conferir(novo, self.ana)
        self.assertIsNotNone(novo.confirmado_em)
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="sso_dominio_confirmado").exists())

    def test_nomes_recusados(self):
        for nome in ("empresa", "", "a b.com", "empresa.com.br", "x" * 300 + ".com"):
            with self.subTest(nome=nome), self.assertRaises(ValidationError):
                dominios.adicionar(self.organizacao, nome, self.ana)
        with mock.patch("sso.dominios.MAXIMO_DE_DOMINIOS", 1), self.assertRaises(ValidationError):
            dominios.adicionar(self.organizacao, "mais.com.br", self.ana)

    def test_um_dono_por_vez(self):
        outra, beto = organizacao_com_admin("Outra", "beto@example.com")
        deles = dominios.adicionar(outra, "empresa.com.br", beto)
        with self.dns(self.dominio.texto_dns, deles.texto_dns), self.assertRaisesMessage(ValidationError, "já confirmou"):
            dominios.conferir(deles, beto)
        # the first record is gone from the DNS: the domain changed hands
        with self.dns(deles.texto_dns):
            dominios.conferir(deles, beto)
        self.dominio.refresh_from_db()
        self.assertIsNone(self.dominio.confirmado_em)
        self.assertTrue(
            RegistroDeAuditoria.objects.filter(organizacao=self.organizacao, acao="sso_dominio_perdido").exists()
        )

    def test_dns(self):
        registro = mock.Mock(strings=[b"cardume=", b"abc"])
        with mock.patch("sso.dominios.dns.resolver.resolve", return_value=[registro]):
            self.assertEqual(dominios.textos_do_dns("x.com"), ["cardume=abc"])
        with mock.patch("sso.dominios.dns.resolver.resolve", side_effect=dns.resolver.NXDOMAIN):
            self.assertEqual(dominios.textos_do_dns("x.com"), [])
        with mock.patch("sso.dominios.dns.resolver.resolve", side_effect=dns.exception.Timeout), self.assertRaises(
            ValidationError
        ):
            dominios.textos_do_dns("x.com")

    def test_paginas(self):
        self.client.force_login(self.ana)
        self.client.post(self.rota("adicionar_dominio"), {"nome": "filial.com.br"})
        novo = Dominio.objects.get(nome="filial.com.br")
        self.assertContains(self.client.get(self.rota("configurar")), novo.texto_dns)
        self.assertContains(self.client.post(self.rota("adicionar_dominio"), {"nome": "x"}, follow=True), "Digite um")
        with self.dns():
            resposta = self.client.post(self.rota("dominio", novo.pk), {"acao": "conferir"}, follow=True)
        self.assertContains(resposta, "ainda não aparece")
        with self.dns(novo.texto_dns):
            resposta = self.client.post(self.rota("dominio", novo.pk), {"acao": "conferir"}, follow=True)
        self.assertContains(resposta, "filial.com.br confirmado")
        self.client.post(self.rota("dominio", novo.pk), {"acao": "apagar"})
        self.assertFalse(Dominio.objects.filter(pk=novo.pk).exists())


class ConversaTestes(Base):
    """The protocol: what goes to the provider and what is accepted from it."""

    def setUp(self):
        super().setUp()
        self.bia = membro(self.organizacao, "bia@empresa.com.br", nome="Bia Lima")

    def test_ida_e_volta(self):
        resposta = self.entrar(proximo=f"/o/{self.slug}/tarefas/")
        self.assertRedirects(resposta, f"/o/{self.slug}/tarefas/", fetch_redirect_response=False)
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")
        pedido = self.provedor.pedido
        self.assertEqual((pedido["response_type"], pedido["scope"]), ("code", "openid email profile"))
        campos, chamada = self.provedor.formulario_do_token()
        self.assertEqual(campos["redirect_uri"], f"http://testserver{self.rota('retorno')}")
        # PKCE: the provider can check that whoever exchanges the code is who asked for it
        desafio = base64.urlsafe_b64encode(hashlib.sha256(campos["code_verifier"].encode()).digest()).rstrip(b"=")
        self.assertEqual(desafio.decode(), pedido["code_challenge"])
        self.assertEqual(
            chamada.get_header("Authorization"), "Basic " + base64.b64encode(b"cardume:s3gr3do%3A%25").decode()
        )

    def test_segredo_no_corpo(self):
        self.provedor.configuracao["token_endpoint_auth_methods_supported"] = ["client_secret_post"]
        self.entrar()
        campos, chamada = self.provedor.formulario_do_token()
        self.assertEqual((campos["client_id"], campos["client_secret"]), ("cardume", "s3gr3do:%"))
        self.assertIsNone(chamada.get_header("Authorization"))

    def test_tokens_recusados(self):
        agora = int(time.time())
        for nome, mudar in {
            "other client": {"aud": "outro"},
            "made for another client": {"aud": ["cardume", "outro"], "azp": "outro"},
            "other issuer": {"iss": "https://outro.example"},
            "other sign-in": {"nonce": "outro"},
            "no nonce": {"nonce": None},
            "expired": {"exp": agora - 3600},
            "no expiry": {"exp": None},
            "no person": {"sub": None},
        }.items():
            with self.subTest(nome):
                self.provedor.mudar = mudar
                self.assertRecusada(self.entrar(), "não passou na conferência")
                self.assertIsNone(self.quem_entrou())

    def test_assinaturas_recusadas(self):
        self.provedor.assinar_com = OUTRA_CHAVE
        self.assertRecusada(self.entrar(), "não passou na conferência")
        # a token anyone could make: signed with a shared secret, or not signed
        for algoritmo, chave in (("HS256", "s3gr3do:%" * 8), ("none", "")):
            with self.subTest(algoritmo):
                self.provedor.algoritmo, self.provedor.assinar_com = algoritmo, chave
                self.assertRecusada(self.entrar(), "não passou na conferência")
        self.assertIsNone(self.quem_entrou())

    def test_chave_trocada_no_provedor(self):
        self.entrar()
        self.client.logout()
        self.provedor.chave, self.provedor.kid = OUTRA_CHAVE, "chave-2"
        self.entrar()
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")
        # an unknown key does not make the server read the keys again and again
        self.client.logout()
        self.provedor.kid = "chave-3"
        lidas = len([item for item in self.provedor.chamadas if item.full_url.endswith("/chaves")])
        self.provedor.chave = Provedor().chave
        self.assertRecusada(self.entrar(), "não passou na conferência")
        self.assertEqual(len([item for item in self.provedor.chamadas if item.full_url.endswith("/chaves")]), lidas)

    def test_volta_so_uma_vez(self):
        ida = self.client.get(self.rota("entrar"))
        volta = self.provedor.ir(ida)
        self.client.get(self.rota("retorno"), volta)
        self.client.logout()
        self.assertRecusada(self.client.get(self.rota("retorno"), volta), "venceu ou já foi usado")
        # nor one started in another browser
        volta = self.provedor.ir(self.client_class().get(self.rota("entrar")))
        self.assertRecusada(self.client.get(self.rota("retorno"), volta), "venceu ou já foi usado")
        self.assertRecusada(self.client.get(self.rota("retorno")), "venceu ou já foi usado")

    def test_volta_tarde_ou_depois_de_mudar(self):
        volta = self.provedor.ir(self.client.get(self.rota("entrar")))
        with mock.patch("sso.pedidos.time.time", return_value=time.time() + pedidos.VALIDADE):
            self.assertRecusada(self.client.get(self.rota("retorno"), volta), "venceu")
        volta = self.provedor.ir(self.client.get(self.rota("entrar")))
        self.mudar(cliente="outro")
        self.assertRecusada(self.client.get(self.rota("retorno"), volta), "venceu")
        self.mudar(cliente="cardume")
        volta = self.provedor.ir(self.client.get(self.rota("entrar")))
        self.mudar(ativa=False)
        self.assertRecusada(self.client.get(self.rota("retorno"), volta), "foi desligada")

    def test_poucos_pedidos_por_navegador(self):
        for _i in range(pedidos.MAXIMO + 3):
            ida = self.client.get(self.rota("entrar"))
        self.assertEqual(len(self.client.session[pedidos.SESSAO]), pedidos.MAXIMO)
        self.assertEqual(self.client.get(self.rota("retorno"), self.provedor.ir(ida)).status_code, 302)

    def test_erros_do_provedor(self):
        self.assertRecusada(self.entrar(error="access_denied", error_description="Ligue 0800"), "não autorizou")
        resposta = self.entrar(error="server_error", error_description="Ligue 0800")
        self.assertRecusada(resposta, "respondeu com um erro")
        # what comes in the address is not shown to people: anyone can write a link
        self.assertNotIn("0800", resposta.context["mensagem"])
        self.assertRecusada(self.entrar(iss="https://outro.example"), "não veio do provedor")
        self.provedor.erro_no_token = {"error": "invalid_client"}
        self.assertRecusada(self.entrar(), "Não deu para confirmar")

    def test_provedor_fora_do_ar(self):
        self.provedor.configuracao["issuer"] = "https://outro.example"
        self.assertRecusada(self.client.get(self.rota("entrar")), "não respondeu")
        with override_settings(SSO_REDE_INTERNA=False), mock.patch(
            "modulos.rede.socket.getaddrinfo", return_value=[(None, None, None, "", ("10.0.0.5", 443))]
        ):
            chamadas = len(self.provedor.chamadas)
            self.assertRecusada(self.client.get(self.rota("entrar")), "não respondeu")
            self.assertEqual(len(self.provedor.chamadas), chamadas)

    def test_configuracoes_ruins(self):
        ruins = [{"jwks_uri": None}, {"authorization_endpoint": "javascript:alert(1)"}]
        for mudanca in ruins:
            with self.subTest(mudanca):
                oidc.esquecer(self.conta)
                boa = dict(self.provedor.configuracao)
                self.provedor.configuracao = {**boa, **mudanca}
                with self.assertRaises(oidc.FalhaDoProvedor):
                    oidc.configuracao(EMISSOR)
                self.provedor.configuracao = boa
        with mock.patch("sso.provedor.TAMANHO_MAXIMO", 10), self.assertRaises(oidc.FalhaDoProvedor):
            oidc.configuracao(EMISSOR)

    def test_respostas_ruins(self):
        for resposta in (b"<html>", b"[1]"):
            with self.subTest(resposta), mock.patch(
                "sso.provedor._abridor.open", return_value=contextlib.nullcontext(io.BytesIO(resposta))
            ), self.assertRaisesMessage(oidc.FalhaDoProvedor, "not a JSON object"):
                oidc._chamar(f"{EMISSOR}/x")
        for erro, texto in (
            (TimeoutError("timed out"), "timed out"),
            (urllib.error.HTTPError(EMISSOR, 502, "erro", hdrs={}, fp=io.BytesIO(b"<html>")), "HTTP 502"),
        ):
            with self.subTest(texto), mock.patch("sso.provedor._abridor.open", side_effect=erro), self.assertRaisesMessage(
                oidc.FalhaDoProvedor, texto
            ):
                oidc._chamar(f"{EMISSOR}/x")

    def test_provedor_sem_chaves(self):
        original = self.provedor.abrir

        def sem_chaves(pedido, timeout=None):
            if pedido.full_url.endswith("/chaves"):
                return self.provedor.responder({"keys": []})
            return original(pedido, timeout)

        with mock.patch("sso.provedor._abridor.open", side_effect=sem_chaves):
            self.assertRecusada(self.entrar(), "Não deu para confirmar")

    def test_email_so_no_userinfo(self):
        self.provedor.pessoa = {"sub": "p-1"}
        self.assertRecusada(self.entrar(), "não informou o seu e-mail")
        self.provedor.configuracao["userinfo_endpoint"] = f"{EMISSOR}/pessoa"
        oidc.esquecer(self.conta)
        self.provedor.usuario = {"sub": "outra", "email": "bia@empresa.com.br"}
        self.assertRecusada(self.entrar(), "Não deu para confirmar")
        self.provedor.usuario = {"sub": "p-1", "email": "bia@empresa.com.br"}
        self.entrar()
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")

    def test_email_nao_confirmado_no_provedor(self):
        for valor in (False, "false"):
            self.provedor.mudar = {"email_verified": valor}
            self.assertRecusada(self.entrar(), "não foi confirmado")
        self.provedor.mudar = {"email_verified": "true"}
        self.assertEqual(self.entrar().status_code, 302)

    def test_google(self):
        self.provedor.emissor = self.provedor.configuracao["issuer"] = oidc.EMISSOR_DO_GOOGLE
        self.mudar(tipo="google", emissor=oidc.EMISSOR_DO_GOOGLE)
        # a personal Google account opened with the company's address does not carry the company's domain
        self.assertRecusada(self.entrar(), "não é uma conta do Google Workspace")
        self.provedor.mudar = {"hd": "outra.com.br"}
        self.assertRecusada(self.entrar(), "não é uma conta do Google Workspace")
        self.provedor.mudar = {"hd": "empresa.com.br", "email_verified": True}
        self.entrar()
        self.assertEqual(self.provedor.pedido["hd"], "empresa.com.br")
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")

    def test_microsoft(self):
        emissor = oidc.EMISSOR_DA_MICROSOFT.format(diretorio=DIRETORIO)
        self.provedor.emissor = self.provedor.configuracao["issuer"] = emissor
        self.mudar(tipo="microsoft", emissor=emissor)
        self.provedor.pessoa = {"sub": "p-1", "preferred_username": "Bia@empresa.com.br"}
        self.entrar()
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")


class QuemEntraTestes(Base):
    def test_so_dominio_confirmado(self):
        """An organization's provider can say anything: it only counts for the emails of the domains it proved."""
        _outra, beto = organizacao_com_admin("Outra", "beto@vitima.com.br")
        self.provedor.pessoa["email"] = "beto@vitima.com.br"
        self.mudar(entrada_automatica=True)
        self.assertRecusada(self.entrar(), "não é um dos confirmados")
        # adding the domain is not enough, without the proof
        Dominio.objects.create(organizacao=self.organizacao, nome="vitima.com.br")
        self.assertRecusada(self.entrar(), "não é um dos confirmados")
        for email in ("beto@sub.empresa.com.br", "beto@empresa.com.br.vitima.com"):
            self.provedor.pessoa["email"] = email
            self.assertRecusada(self.entrar(), "não é um dos confirmados")
        self.assertIsNone(self.quem_entrou())
        self.assertFalse(Vinculo.objects.exists())

    def test_sem_convite(self):
        resposta = self.entrar()
        self.assertRecusada(resposta, "ainda não faz parte")
        # trying again asks for the account, or the provider would send the same one back
        self.provedor.ir(self.client.get(resposta.context["de_novo"]))
        self.assertEqual(self.provedor.pedido["prompt"], "login")
        self.mudar(tipo="microsoft")
        self.provedor.ir(self.client.get(resposta.context["de_novo"]))
        self.assertEqual(self.provedor.pedido["prompt"], "select_account")
        self.mudar(tipo="oidc")
        self.assertFalse(Usuario.objects.filter(email="bia@empresa.com.br").exists())

    def test_entrada_automatica(self):
        self.mudar(entrada_automatica=True, papel="convidado")
        self.provedor.pessoa["name"] = "  Bia   Lima "
        self.entrar()
        bia = Usuario.objects.get(email="bia@empresa.com.br")
        self.assertEqual((self.quem_entrou(), bia.nome, bia.has_usable_password()), (bia.email, "Bia Lima", False))
        self.assertTrue(EmailAddress.objects.filter(user=bia, verified=True, primary=True).exists())
        self.assertEqual(self.organizacao.membros.get(usuario=bia).papel, "convidado")
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="membro_adicionado", pessoa=bia).exists())

    def test_entrada_automatica_com_perfil(self):
        perfil = organizacoes.criar_perfil(self.organizacao, "Atendimento", ["cards.comentar"])
        self.mudar(entrada_automatica=True, papel="perfil", perfil=perfil)
        self.entrar()
        self.assertEqual(self.organizacao.membros.get(usuario__email="bia@empresa.com.br").perfil, perfil)
        # the profile was deleted: the ones who come next see the least, not the most
        self.mudar(perfil=None)
        self.assertEqual(self.conta.valor_do_acesso, "convidado")

    def test_convite(self):
        organizacoes.convidar(self.organizacao, "bia@empresa.com.br", "convidado", por=self.ana)
        self.entrar()
        self.assertEqual(self.organizacao.membros.get(usuario__email="bia@empresa.com.br").papel, "convidado")
        self.assertFalse(Convite.objects.exists())

    def test_mudou_de_email_na_empresa(self):
        self.mudar(entrada_automatica=True)
        self.entrar()
        self.client.logout()
        self.provedor.pessoa["email"] = "bia.souza@empresa.com.br"
        self.entrar()
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")
        self.assertEqual(Usuario.objects.filter(email__endswith="@empresa.com.br").count(), 1)

    def test_email_passou_para_outra_pessoa(self):
        self.mudar(entrada_automatica=True)
        self.entrar()
        self.client.logout()
        self.provedor.pessoa = {"sub": "p-2", "email": "bia@empresa.com.br", "name": "Bianca Reis"}
        self.assertRecusada(self.entrar(), "já entrou aqui com outra conta")
        self.assertIsNone(self.quem_entrou())
        # once the first person is out of the organization, the address is the second one's
        organizacoes.remover_membro(self.organizacao.membros.get(usuario__email="bia@empresa.com.br"), por=self.ana)
        self.assertFalse(Vinculo.objects.exists())
        self.assertEqual(self.entrar().status_code, 302)

    def test_levou_a_conta_para_um_email_pessoal(self):
        self.mudar(entrada_automatica=True)
        self.entrar()
        self.client.logout()
        Usuario.objects.filter(email="bia@empresa.com.br").update(email="bia@pessoal.example")
        EmailAddress.objects.update(email="bia@pessoal.example")
        self.entrar()
        # the company opens a new account, not the one that is now personal
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")

    def test_conta_aberta_antes_por_outra_pessoa(self):
        """Someone signs up with the email of a person who has not arrived yet, and never confirms it."""
        impostor = Usuario.objects.create_user("bia@empresa.com.br", "senha-do-impostor")
        EmailAddress.objects.create(user=impostor, email=impostor.email, verified=False, primary=True)
        EmailAddress.objects.create(user=impostor, email="impostor@example.com", verified=True)
        navegador = self.client_class()
        navegador.force_login(impostor)
        # the modules that hand out keys hear of it, to drop the impostor's
        avisados = []
        conta_retomada.connect(ouvinte := lambda usuario, **kwargs: avisados.append(usuario))
        self.addCleanup(conta_retomada.disconnect, ouvinte)
        self.mudar(entrada_automatica=True)
        resposta = self.entrar()
        self.assertContains(self.client.get(resposta["Location"]), "a senha antiga deixou de valer")
        impostor.refresh_from_db()
        self.assertFalse(impostor.has_usable_password())
        self.assertEqual(
            list(EmailAddress.objects.values_list("email", "verified")), [("bia@empresa.com.br", True)]
        )
        self.assertEqual(navegador.get(reverse("contas:conta")).status_code, 302)
        self.assertEqual(avisados, [impostor])

    def test_conta_confirmada_guarda_a_senha(self):
        bia = membro(self.organizacao, "bia@empresa.com.br")
        bia.set_password("senha-da-bia")
        bia.save()
        EmailAddress.objects.create(user=bia, email=bia.email, verified=True, primary=True)
        self.entrar()
        bia.refresh_from_db()
        self.assertTrue(bia.check_password("senha-da-bia"))

    def test_email_extra_de_outra_conta(self):
        outra = Usuario.objects.create_user("bia@pessoal.example", "x")
        EmailAddress.objects.create(user=outra, email="bia@empresa.com.br", verified=True)
        self.mudar(entrada_automatica=True)
        self.assertRecusada(self.entrar(), "em outra conta")

    def test_contas_que_nao_entram(self):
        bia = membro(self.organizacao, "bia@empresa.com.br")
        for campos, texto in (({"is_staff": True}, "administra a instalação"), ({"is_active": False}, "desativada")):
            with self.subTest(campos):
                Usuario.objects.filter(pk=bia.pk).update(**{"is_staff": False, "is_active": True, **campos})
                self.assertRecusada(self.entrar(), texto)
                self.assertIsNone(self.quem_entrou())

    def test_troca_de_pessoa_na_sessao(self):
        self.mudar(entrada_automatica=True)
        self.client.force_login(self.ana)
        self.entrar()
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")

    def test_proximo_so_deste_site(self):
        self.mudar(entrada_automatica=True)
        for proximo in ("https://outro.example/", "//outro.example/", "javascript:alert(1)"):
            resposta = self.entrar(proximo=proximo)
            self.assertRedirects(resposta, f"/o/{self.slug}/", fetch_redirect_response=False)

    def test_dados_pessoais(self):
        self.mudar(entrada_automatica=True)
        self.entrar()
        dados = exportar_dados(Usuario.objects.get(email="bia@empresa.com.br"))["modulos"]["sso"]
        self.assertEqual(dados["contas_da_empresa"][0]["identificador"], "p-1")


class ObrigatoriaTestes(Base):
    def setUp(self):
        super().setUp()
        self.mudar(obrigatoria=True)
        self.bia = membro(self.organizacao, "bia@empresa.com.br")
        self.painel = reverse("trabalho:painel", args=[self.slug])

    def test_quem_entrou_com_senha(self):
        self.client.force_login(self.bia)
        resposta = self.client.get(reverse("trabalho:tarefas", args=[self.slug]) + "?a=1")
        self.assertRedirects(
            resposta, f"{self.rota('entrar')}?next=/o/{self.slug}/tarefas/%3Fa%3D1", fetch_redirect_response=False
        )
        resposta = self.client.get(self.painel, headers={"HX-Request": "true"})
        self.assertIn(self.rota("entrar"), resposta["HX-Redirect"])
        self.assertEqual(self.client.post(reverse("trabalho:fluxos", args=[self.slug])).status_code, 302)
        self.entrar()
        self.assertEqual(self.client.get(self.painel).status_code, 200)

    def test_quem_fica_de_fora(self):
        de_fora = membro(self.organizacao, "cliente@example.com")
        for pessoa in (self.ana, de_fora):
            self.client.force_login(pessoa)
            self.assertEqual(self.client.get(self.painel).status_code, 200)
        self.client.force_login(self.bia)
        for mudanca in ({"obrigatoria": False}, {"obrigatoria": True, "ativa": False}):
            self.mudar(**mudanca)
            self.assertEqual(self.client.get(self.painel).status_code, 200)

    def test_vence(self):
        self.entrar()
        sessao = self.client.session
        sessao[servicos.SESSAO] = {str(self.organizacao.pk): int(time.time()) - servicos.RENOVAR_APOS}
        sessao.save()
        self.assertEqual(self.client.get(self.painel).status_code, 302)
        # what an open page sends still goes through for a while
        self.assertEqual(self.client.get(self.painel, headers={"HX-Request": "true"}).status_code, 200)
        sessao[servicos.SESSAO] = {str(self.organizacao.pk): int(time.time()) - servicos.VALE_POR}
        sessao.save()
        self.assertIn("HX-Redirect", self.client.get(self.painel, headers={"HX-Request": "true"}))

    def test_so_nesta_organizacao(self):
        outra, _beto = organizacao_com_admin("Outra", "beto@example.com")
        Membro.objects.create(organizacao=outra, usuario=self.bia)
        self.client.force_login(self.bia)
        self.assertEqual(self.client.get(reverse("trabalho:painel", args=[outra.slug])).status_code, 200)
        # the sign-in at one company is not the other's
        ContaDaEmpresa.objects.create(
            organizacao=outra, tipo="oidc", emissor=EMISSOR, cliente="x", segredo="x", ativa=True, obrigatoria=True
        )
        outra.estado_dos_modulos = {"sso": True}
        outra.save()
        Dominio.objects.filter(pk=self.dominio.pk).update(confirmado_em=None)
        Dominio.objects.create(organizacao=outra, nome="empresa.com.br", confirmado_em=timezone.now())
        sessao = self.client.session
        sessao[servicos.SESSAO] = {str(self.organizacao.pk): int(time.time())}
        sessao.save()
        self.assertEqual(self.client.get(reverse("trabalho:painel", args=[outra.slug])).status_code, 302)


class PaginaDeEntradaTestes(Base):
    def test_botao(self):
        login = reverse("account_login")
        self.assertContains(self.client.get(f"{login}?next=/o/{self.slug}/"), f"/sso/?next=%2Fo%2F{self.slug}%2F")
        self.mudar(ativa=False)
        self.assertNotContains(self.client.get(login), "Entrar com a conta da empresa")

    @override_settings(DOMINIOS_PROPRIOS=True, ALLOWED_HOSTS=["*"], HOSTS_DA_INSTALACAO=["testserver"])
    def test_no_dominio_da_organizacao(self):
        self.organizacao.dominio = "projetos.empresa.com.br"
        self.organizacao.save()
        cabecalhos = {"host": "projetos.empresa.com.br"}
        self.assertContains(self.client.get(reverse("account_login"), headers=cabecalhos), self.rota("entrar"))
        ida = self.client.get(self.rota("entrar"), headers=cabecalhos)
        self.provedor.ir(ida)
        self.assertEqual(self.provedor.pedido["redirect_uri"], f"http://projetos.empresa.com.br{self.rota('retorno')}")
        outra, _beto = organizacao_com_admin("Outra", "beto@example.com")
        outra.estado_dos_modulos = {"sso": True}
        outra.save()
        self.assertEqual(
            self.client.get(reverse("sso:entrar", args=[outra.slug]), headers=cabecalhos).status_code, 404
        )

    def test_pelo_email(self):
        url = reverse("sso-geral:pelo_email")
        self.assertContains(self.client.get(url), "e-mail da empresa")
        ida = self.client.post(url, {"email": "Bia@Empresa.com.br", "next": f"/o/{self.slug}/tarefas/"})
        self.provedor.ir(ida)
        self.assertEqual(self.provedor.pedido["login_hint"], "Bia@Empresa.com.br")
        for email in ("bia@outra.com.br", "bia", ""):
            self.assertContains(self.client.post(url, {"email": email}), "Nenhuma empresa")
        self.mudar(ativa=False)
        self.assertContains(self.client.post(url, {"email": "bia@empresa.com.br"}), "Nenhuma empresa")
        self.mudar(ativa=True)
        oidc.esquecer(self.conta)
        self.provedor.configuracao["issuer"] = "outro"
        self.assertContains(self.client.post(url, {"email": "bia@empresa.com.br"}), "não respondeu")

    def test_desligado(self):
        self.mudar(ativa=False)
        self.assertEqual(self.client.get(self.rota("entrar")).status_code, 404)
        self.conta.delete()
        self.assertEqual(self.client.get(self.rota("retorno")).status_code, 404)
        self.organizacao.estado_dos_modulos = {}
        self.organizacao.save()
        self.assertEqual(self.client.get(self.rota("entrar")).status_code, 404)


class ConfigurarTestes(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def salvar(self, **dados):
        return self.client.post(self.rota("salvar_conta"), {"tipo": "oidc", "emissor": EMISSOR, "cliente": "cardume", **dados})

    def test_so_admin(self):
        self.client.force_login(membro(self.organizacao, "bia@empresa.com.br"))
        self.assertEqual(self.client.get(self.rota("configurar")).status_code, 403)
        self.assertEqual(self.client.post(self.rota("testar")).status_code, 403)

    def test_do_zero(self):
        self.conta.delete()
        pagina = self.client.get(self.rota("configurar"))
        self.assertContains(pagina, "Google Workspace")
        self.assertContains(self.client.get(self.rota("configurar") + "?tipo=google"), f"http://testserver{self.rota('retorno')}")
        self.assertRedirects(self.salvar(segredo="abc"), self.rota("configurar"))
        conta = ContaDaEmpresa.objects.get()
        self.assertEqual((conta.emissor, conta.segredo, conta.ativa), (EMISSOR, "abc", False))
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="sso_conta_salva").exists())
        self.assertContains(self.client.get(reverse("configuracoes", args=[self.slug])), self.rota("configurar"))

    def test_segredo_nunca_volta(self):
        self.assertNotContains(self.client.get(self.rota("configurar")), "s3gr3do")
        self.salvar(segredo="")
        self.conta.refresh_from_db()
        self.assertEqual((self.conta.segredo, self.conta.ativa), ("s3gr3do:%", True))
        # a new secret does not turn it off; a new client does, and forgets who was linked
        Vinculo.objects.create(conta=self.conta, usuario=self.ana, identificador="1")
        self.salvar(segredo="novo")
        self.conta.refresh_from_db()
        self.assertEqual((self.conta.segredo, self.conta.ativa, self.conta.vinculos.count()), ("novo", True, 1))
        self.salvar(segredo="", cliente="outro")
        self.conta.refresh_from_db()
        self.assertEqual((self.conta.ativa, self.conta.testada_em, self.conta.vinculos.count()), (False, None, 0))

    def test_provedor_errado(self):
        for emissor in ("ftp://x", "https://naoexiste.example"):
            self.assertContains(self.salvar(segredo="x", emissor=emissor), 'class="errorlist"')
        self.assertContains(
            self.client.post(self.rota("salvar_conta"), {"tipo": "microsoft", "emissor": "common", "cliente": "x", "segredo": "x"}),
            "ID do diretório tem a forma",
        )
        self.assertEqual(self.client.post(self.rota("salvar_conta"), {"tipo": "x"}).status_code, 404)
        self.conta.refresh_from_db()
        self.assertEqual((self.conta.tipo, self.conta.emissor), ("oidc", EMISSOR))

    def test_google_e_microsoft(self):
        self.provedor.configuracao["issuer"] = oidc.EMISSOR_DO_GOOGLE
        # another kind of provider asks for its own secret
        dados = {"tipo": "google", "cliente": "g", "segredo": ""}
        self.assertContains(self.client.post(self.rota("salvar_conta"), dados), 'class="errorlist"')
        self.client.post(self.rota("salvar_conta"), {**dados, "segredo": "x"})
        self.conta.refresh_from_db()
        self.assertEqual((self.conta.tipo, self.conta.emissor, self.conta.ativa), ("google", oidc.EMISSOR_DO_GOOGLE, False))
        emissor = oidc.EMISSOR_DA_MICROSOFT.format(diretorio=DIRETORIO)
        self.provedor.configuracao["issuer"] = emissor
        self.client.post(
            self.rota("salvar_conta"), {"tipo": "microsoft", "emissor": DIRETORIO.upper(), "cliente": "m", "segredo": "x"}
        )
        self.conta.refresh_from_db()
        self.assertEqual(self.conta.emissor, emissor)
        self.assertContains(self.client.get(self.rota("configurar")), f'value="{DIRETORIO}"')

    def fazer_teste(self, **volta):
        ida = self.client.post(self.rota("testar"))
        return self.client.get(self.rota("retorno"), {**self.provedor.ir(ida), **volta}, follow=True)

    def test_testar(self):
        self.mudar(testada_em=None, ativa=False)
        self.assertContains(self.fazer_teste(), "Funcionou: o provedor reconheceu Bia Lima")
        self.conta.refresh_from_db()
        self.assertIsNotNone(self.conta.testada_em)
        # nobody came in, and nobody was created
        self.assertEqual(self.quem_entrou(), self.ana.email)
        self.assertFalse(Usuario.objects.filter(email="bia@empresa.com.br").exists())

    def test_teste_que_nao_passa(self):
        self.mudar(testada_em=None, ativa=False)
        self.provedor.erro_no_token = {"error": "invalid_client", "error_description": "wrong secret"}
        self.assertContains(self.fazer_teste(), "invalid_client wrong secret")
        self.provedor.erro_no_token = None
        self.provedor.pessoa["email"] = "bia@outra.com.br"
        self.assertContains(self.fazer_teste(), "não é um dos confirmados")
        self.provedor.configuracao["issuer"] = "outro"
        self.assertContains(self.client.post(self.rota("testar"), follow=True), "O teste não passou")
        self.conta.refresh_from_db()
        self.assertIsNone(self.conta.testada_em)

    def test_opcoes(self):
        self.mudar(testada_em=None, ativa=False)
        dados = {"ativa": "on", "obrigatoria": "on", "entrada_automatica": "on", "acesso": "convidado"}
        self.assertContains(self.client.post(self.rota("salvar_opcoes"), dados), "Teste a entrada antes")
        self.mudar(testada_em=timezone.now())
        self.client.post(self.rota("salvar_opcoes"), dados)
        self.conta.refresh_from_db()
        self.assertEqual(
            (self.conta.ativa, self.conta.obrigatoria, self.conta.entrada_automatica, self.conta.papel),
            (True, True, True, "convidado"),
        )
        self.assertEqual(
            set(RegistroDeAuditoria.objects.filter(acao__startswith="sso_").values_list("acao", flat=True)),
            {"sso_ligado", "sso_obrigatorio", "sso_entrada_automatica"},
        )
        self.assertContains(self.client.get(self.rota("configurar")), "Endereço direto da entrada")
        # an admin joins by someone's decision, never on their own
        self.assertContains(self.client.post(self.rota("salvar_opcoes"), {**dados, "acesso": "admin"}), "errorlist")
        self.assertContains(self.client.post(self.rota("salvar_opcoes"), {"obrigatoria": "on"}), "Só dá para exigir")
        self.dominio.delete()
        self.assertContains(self.client.post(self.rota("salvar_opcoes"), dados), "Confirme um domínio")
        self.client.post(self.rota("salvar_opcoes"), {"acesso": "convidado"})
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="sso_desligado").exists())

    def test_apagar(self):
        self.client.post(self.rota("apagar_conta"))
        self.assertFalse(ContaDaEmpresa.objects.exists())
        self.assertTrue(RegistroDeAuditoria.objects.filter(acao="sso_conta_apagada").exists())
