"""Signing in through a SAML provider: the setup from its metadata, what is accepted in a response, and the way back,
which comes from another site without the session's cookie."""

import base64
from datetime import UTC, datetime, timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from sso import oidc, provedor, saml, views
from sso.models import ContaDaEmpresa, Dominio, Vinculo
from sso.tests.provedor import EMISSOR, OUTRA_CHAVE, SHA1, SHA256, ProvedorSaml
from trabalho.tests.fabrica import membro, organizacao_com_admin

Usuario = get_user_model()


@override_settings(SSO_REDE_INTERNA=True, ENDERECO_DO_SITE="http://testserver")
class Base(TestCase):
    def setUp(self):
        self.organizacao, self.ana = organizacao_com_admin()
        self.organizacao.estado_dos_modulos = {"sso": True}
        self.organizacao.save()
        self.slug = self.organizacao.slug
        Dominio.objects.create(organizacao=self.organizacao, nome="empresa.com.br", confirmado_em=timezone.now())
        self.provedor = ProvedorSaml()
        self.enterContext(self.provedor.no_ar())
        for modulo in (oidc, saml, views):
            self.enterContext(mock.patch.object(modulo, "logger"))

    def rota(self, nome):
        return reverse(f"sso:{nome}", args=[self.slug])

    def assertRecusada(self, resposta, texto):
        self.assertContains(resposta, texto, status_code=403)


class ComConta(Base):
    def setUp(self):
        super().setUp()
        self.conta = ContaDaEmpresa.objects.create(
            organizacao=self.organizacao,
            tipo="saml",
            cliente=f"http://testserver{self.rota('metadados')}",
            metadados=self.provedor.metadados,
            **saml.ler_metadados(self.provedor.documento()),
            testada_em=timezone.now(),
            ativa=True,
        )
        self.bia = membro(self.organizacao, "bia@empresa.com.br")

    def entrar(self, proximo="", **mudar):
        """The whole way, with the browser already sending the session's cookie."""
        self.client.logout()
        self.provedor.mudar = mudar
        ida = self.client.get(self.rota("entrar"), {"next": proximo} if proximo else {})
        self.assertEqual(ida.status_code, 302, ida.content[:300])
        return self.client.post(self.rota("retorno_saml"), self.provedor.ir(ida))

    def quem_entrou(self):
        pk = self.client.session.get("_auth_user_id")
        return Usuario.objects.get(pk=pk).email if pk else None


class RespostaTestes(ComConta):
    def test_ida_e_volta(self):
        resposta = self.entrar(proximo=f"/o/{self.slug}/tarefas/")
        self.assertRedirects(resposta, f"/o/{self.slug}/tarefas/", fetch_redirect_response=False)
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")
        self.assertEqual(Vinculo.objects.get().identificador, "p-1")
        pedido = self.provedor.pedido
        self.assertEqual(pedido.get("Destination"), f"{EMISSOR}/entrar?app=1&x=2")
        self.assertEqual(pedido.findtext("{*}Issuer"), self.conta.cliente)
        self.assertIsNone(pedido.get("ForceAuthn"))
        self.assertTrue(self.provedor.destino.query.startswith("app=1&x=2&SAMLRequest="))

    def test_assinatura_na_mensagem(self):
        self.provedor.assinar = "response"
        self.assertEqual(self.entrar().status_code, 302)

    def assertMotivo(self, motivo):
        """The person sees one sentence for all of these; the log says what was wrong."""
        self.assertIn(motivo, str(saml.logger.warning.call_args.args[-1]))
        self.assertIsNone(self.quem_entrou())

    def test_respostas_recusadas(self):
        for motivo, mudar in {
            "is not a valid audience": {"publico": "https://outro.example"},
            "does not name its audience": {"publico": ""},
            "Invalid issuer": {"emissor": "https://outro.example"},
            "The response was received at": {"volta": "http://testserver/outro/"},
            "expired": {"ate": datetime.now(UTC) - timedelta(hours=1)},
            "does not match the ID of the AuthNRequest": {"responde": "_outro"},
        }.items():
            with self.subTest(motivo):
                self.assertRecusada(self.entrar(**mudar), "não passou na conferência")
                self.assertMotivo(motivo)

    def test_resposta_de_outro_pedido_disfarcada(self):
        """Only the assertion is signed, so the outside of the message can be made to match a sign-in under way."""
        for responde, motivo in (
            ("_outro", "A valid SubjectConfirmation was not found"),
            ("", "does not answer this sign-in's request"),
        ):
            with self.subTest(responde):
                volta = self.provedor.ir(self.client.get(self.rota("entrar")))
                self.provedor.mudar = {"responde": responde, "responde_por_fora": self.provedor.pedido.get("ID")}
                volta["SAMLResponse"] = self.provedor.resposta()
                self.provedor.mudar = {}
                self.assertRecusada(self.client.post(self.rota("retorno_saml"), volta), "não passou na conferência")
                self.assertMotivo(motivo)

    def test_assinaturas_recusadas(self):
        outra = '<saml:Assertion xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion"/></samlp:Response>'
        for assinar, algoritmos, trocar, motivo in (
            ("", SHA256, None, "No Signature found"),
            ("assertion", SHA1, None, "Deprecated"),
            ("assertion", SHA256, ("bia@empresa", "ana@empresa"), "Signature validation failed"),
            ("response", SHA256, ("bia@empresa", "ana@empresa"), "Signature validation failed"),
            ("assertion", SHA256, ("</samlp:Response>", outra), "must contain 1 assertion"),
        ):
            with self.subTest(motivo, assinar=assinar):
                self.provedor.assinar, self.provedor.algoritmos = assinar, algoritmos
                mudar = {"trocar": lambda texto, trocar=trocar: texto.replace(*trocar)} if trocar else {}
                self.assertRecusada(self.entrar(**mudar), "não passou na conferência")
                self.assertMotivo(motivo)

    def test_documentos_ruins(self):
        bomba = b'<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
        for texto in ("", "%%%", base64.b64encode(b"<a>").decode(), base64.b64encode(bomba).decode()):
            with self.subTest(texto):
                self.client.logout()
                volta = self.provedor.ir(self.client.get(self.rota("entrar")))
                resposta = self.client.post(self.rota("retorno_saml"), {**volta, "SAMLResponse": texto})
                self.assertRecusada(resposta, "não passou na conferência")

    def test_volta_so_uma_vez(self):
        volta = self.provedor.ir(self.client.get(self.rota("entrar")))
        self.client.post(self.rota("retorno_saml"), volta)
        self.client.logout()
        resposta = self.client.post(self.rota("retorno_saml"), {**volta, "aqui": "1"})
        self.assertRecusada(resposta, "venceu ou já foi usado")

    def test_provedor_recusou(self):
        self.assertRecusada(self.entrar(status="Responder"), "não autorizou")

    def test_certificado_trocado(self):
        self.provedor.usar(OUTRA_CHAVE)
        self.assertEqual(self.entrar().status_code, 302)
        self.conta.refresh_from_db()
        self.assertEqual(self.conta.certificados, saml.ler_metadados(self.provedor.documento())["certificados"])
        # signatures that do not check do not make the server read the metadata again and again
        chamadas = self.provedor.chamadas
        self.provedor.usar(ProvedorSaml().chave)
        self.assertRecusada(self.entrar(), "não passou na conferência")
        self.assertEqual(self.provedor.chamadas, chamadas)

    def test_certificado_trocado_sem_onde_ler(self):
        self.provedor.usar(OUTRA_CHAVE)
        with mock.patch("sso.saml.chamar", side_effect=provedor.FalhaDoProvedor("HTTP 500")):
            self.assertRecusada(self.entrar(), "não passou na conferência")
        ContaDaEmpresa.objects.update(metadados="")
        self.assertRecusada(self.entrar(), "não passou na conferência")

    def test_quem_e(self):
        """The email may come under many names, or be the identifier itself."""
        for atributos, nome_id, nome in (
            ({"urn:oid:0.9.2342.19200300.100.1.3": "nova@empresa.com.br", "firstName": "Nova", "lastName": "Reis"}, "p-2", "Nova Reis"),
            ({}, "Outra@empresa.com.br", ""),
        ):
            with self.subTest(nome_id):
                ContaDaEmpresa.objects.update(entrada_automatica=True)
                self.provedor.atributos, self.provedor.nome_id = atributos, nome_id
                self.assertEqual(self.entrar().status_code, 302)
                usuario = Usuario.objects.get(email=self.quem_entrou())
                self.assertEqual(usuario.nome, nome)
                self.assertEqual(Vinculo.objects.get(usuario=usuario).identificador, nome_id)

    def test_quem_nao_da_para_saber(self):
        self.provedor.formato = "urn:oasis:names:tc:SAML:2.0:nameid-format:transient"
        self.assertRecusada(self.entrar(), "identificador fixo")
        self.provedor.formato = "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
        self.provedor.atributos = {}
        self.assertRecusada(self.entrar(), "não informou o seu e-mail")
        self.provedor.atributos = {"email": "beto@outra.com.br"}
        self.assertRecusada(self.entrar(), "não é um dos confirmados")

    def test_tentar_com_outra_conta(self):
        self.provedor.ir(self.client.get(self.rota("entrar"), {"outra": "1"}))
        self.assertEqual(self.provedor.pedido.get("ForceAuthn"), "true")


class VoltaDeOutroSiteTestes(ComConta):
    def test_sem_o_cookie_da_sessao(self):
        """The provider's page posts to Cardume, and the browser leaves the session's cookie out."""
        volta = self.provedor.ir(self.client.get(self.rota("entrar")))
        de_fora = self.client_class(enforce_csrf_checks=True)
        pagina = de_fora.post(self.rota("retorno_saml"), volta)
        self.assertContains(pagina, volta["SAMLResponse"])
        self.assertContains(pagina, volta["RelayState"])
        self.assertFalse(pagina.cookies, "a new cookie would replace the ones the browser did not send")
        # what that page posts, now from our own site
        self.assertEqual(self.client.post(self.rota("retorno_saml"), {**volta, "aqui": "1"}).status_code, 302)
        self.assertEqual(self.quem_entrou(), "bia@empresa.com.br")
        # and in a browser that started nothing
        self.assertRecusada(de_fora.post(self.rota("retorno_saml"), {**volta, "aqui": "1"}), "venceu ou já foi usado")

    def test_aberto_pelo_painel_do_provedor(self):
        """A response nobody asked for signs nobody in: it starts a sign-in from here."""
        self.provedor.ir(self.client.get(self.rota("entrar")))
        self.provedor.mudar = {"responde": ""}
        volta = {"SAMLResponse": self.provedor.resposta(), "RelayState": ""}
        resposta = self.client_class().post(self.rota("retorno_saml"), volta)
        self.assertRedirects(resposta, self.rota("entrar"), fetch_redirect_response=False)

    def test_cada_protocolo_no_seu_endereco(self):
        self.assertEqual(self.client.get(self.rota("retorno")).status_code, 404)
        self.assertEqual(self.client.get(self.rota("retorno_saml")).status_code, 405)
        ContaDaEmpresa.objects.update(tipo="oidc")
        self.assertEqual(self.client.post(self.rota("retorno_saml")).status_code, 404)


class ConfigurarTestes(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.ana)

    def salvar(self, **dados):
        return self.client.post(self.rota("salvar_conta"), {"tipo": "saml", "metadados": "", "xml": "", **dados})

    def test_pelo_endereco(self):
        pagina = self.client.get(self.rota("configurar") + "?tipo=saml")
        identificador = f"http://testserver{self.rota('metadados')}"
        self.assertContains(pagina, f'value="{identificador}"')
        self.assertContains(pagina, f"http://testserver{self.rota('retorno_saml')}")
        self.assertRedirects(self.salvar(metadados=self.provedor.metadados), self.rota("configurar"))
        conta = ContaDaEmpresa.objects.get()
        self.assertEqual((conta.emissor, conta.cliente), (self.provedor.emissor, identificador))
        self.assertEqual((conta.entrada_saml, conta.ativa), (f"{EMISSOR}/entrar?app=1&x=2", False))
        self.assertContains(self.client.get(self.rota("configurar")), self.provedor.metadados)
        # the test, there and back
        volta = self.provedor.ir(self.client.post(self.rota("testar")))
        self.assertEqual(self.provedor.pedido.get("ForceAuthn"), "true")
        resposta = self.client.post(self.rota("retorno_saml"), volta, follow=True)
        self.assertContains(resposta, "Funcionou: o provedor reconheceu Bia Lima")

    def test_pelo_xml(self):
        self.salvar(xml=self.provedor.documento())
        conta = ContaDaEmpresa.objects.get()
        self.assertEqual((conta.emissor, conta.metadados), (self.provedor.emissor, ""))
        ContaDaEmpresa.objects.update(ativa=True, testada_em=timezone.now())
        # a new certificate of the same provider does not turn it off; another provider does
        self.provedor.usar(OUTRA_CHAVE)
        self.salvar(xml=self.provedor.documento())
        novos, conta = conta.certificados, ContaDaEmpresa.objects.get()
        self.assertNotEqual(conta.certificados, novos)
        self.assertTrue(conta.ativa)
        self.provedor.emissor = "https://outro.example"
        self.salvar(xml=self.provedor.documento())
        self.assertFalse(ContaDaEmpresa.objects.get().ativa)

    def test_metadados_ruins(self):
        sem_entrada = self.provedor.documento().replace("HTTP-Redirect", "HTTP-POST")
        javascript = self.provedor.documento().replace(f"{EMISSOR}/entrar", "javascript:alert(1)//")
        for dados, texto in (
            ({}, "Preencha o endereço dos metadados"),
            ({"xml": "isto não é XML"}, "Não deu para ler"),
            ({"xml": "<a/>"}, "Não deu para ler"),
            ({"xml": sem_entrada}, "HTTP-Redirect binding"),
            ({"xml": javascript}, "not https"),
            ({"metadados": f"{EMISSOR}/nada"}, "HTTP 404"),
            ({"metadados": "ftp://x.example/"}, "errorlist"),
        ):
            with self.subTest(texto):
                self.assertContains(self.salvar(**dados), texto)
        with override_settings(SSO_REDE_INTERNA=False):
            self.assertContains(self.salvar(metadados="https://10.0.0.5/metadados"), "rede interna")
        self.assertFalse(ContaDaEmpresa.objects.exists())

    def test_trocar_de_protocolo(self):
        self.salvar(metadados=self.provedor.metadados)
        configuracao = {
            "issuer": EMISSOR, "authorization_endpoint": f"{EMISSOR}/a", "token_endpoint": f"{EMISSOR}/t", "jwks_uri": f"{EMISSOR}/c",
        }
        with mock.patch("sso.oidc._chamar", return_value=configuracao):
            self.client.post(self.rota("salvar_conta"), {"tipo": "oidc", "emissor": EMISSOR, "cliente": "c", "segredo": "s"})
        conta = ContaDaEmpresa.objects.get()
        self.assertEqual((conta.tipo, conta.metadados, conta.entrada_saml, conta.certificados), ("oidc", "", "", []))
        self.salvar(metadados=self.provedor.metadados)
        conta.refresh_from_db()
        self.assertEqual((conta.tipo, conta.segredo, conta.cliente), ("saml", "", f"http://testserver{self.rota('metadados')}"))

    def test_metadados_do_cardume(self):
        self.client.logout()
        resposta = self.client.get(self.rota("metadados"))
        self.assertEqual(resposta["Content-Type"], "application/samlmetadata+xml")
        self.assertContains(resposta, f'entityID="http://testserver{self.rota("metadados")}"')
        self.assertContains(resposta, f'Location="http://testserver{self.rota("retorno_saml")}"')
