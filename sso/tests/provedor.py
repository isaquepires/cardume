"""Pretend providers, answering the calls the server makes. The OpenID Connect one publishes its configuration and keys
and exchanges codes for ID tokens signed with a real RSA key; the SAML one publishes its metadata and signs responses
with a real certificate."""

import base64
import io
import json
import time
import urllib.error
import warnings
import zlib
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from django.core.cache import cache
from lxml import etree
from onelogin.saml2.utils import OneLogin_Saml2_Utils

# python3-saml still reads the time with datetime.utcnow(); the tests stop on every other deprecated call
warnings.filterwarnings("ignore", r"datetime\.datetime\.utcnow", DeprecationWarning, r"onelogin\.saml2\.")

EMISSOR = "https://login.empresa.example"
CHAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OUTRA_CHAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Provedor:
    def __init__(self, emissor=EMISSOR, chave=CHAVE, kid="chave-1"):
        self.emissor, self.chave, self.kid = emissor, chave, kid
        self.configuracao = {
            "issuer": emissor,
            "authorization_endpoint": f"{emissor}/autorizar",
            "token_endpoint": f"{emissor}/token",
            "jwks_uri": f"{emissor}/chaves",
        }
        self.pessoa = {"sub": "p-1", "email": "bia@empresa.com.br", "name": "Bia Lima"}
        self.usuario = None  # what /pessoa answers
        self.mudar = {}  # claims to change in the next token (None takes one out)
        self.assinar_com = None
        self.algoritmo = "RS256"
        self.pedido = {}  # the parameters the person took to the provider
        self.chamadas = []
        self.erro_no_token = None

    def id_token(self):
        agora = int(time.time())
        dados = {
            "iss": self.emissor,
            "aud": self.pedido.get("client_id"),
            "nonce": self.pedido.get("nonce"),
            "iat": agora,
            "exp": agora + 300,
            **self.pessoa,
            **self.mudar,
        }
        dados = {nome: valor for nome, valor in dados.items() if valor is not None}
        return jwt.encode(dados, self.assinar_com or self.chave, algorithm=self.algoritmo, headers={"kid": self.kid})

    def abrir(self, pedido, timeout=None):
        url = pedido.full_url
        self.chamadas.append(pedido)
        if url.endswith("/.well-known/openid-configuration"):
            return self.responder(self.configuracao)
        if url == self.configuracao["jwks_uri"]:
            chave = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.chave.public_key()))
            return self.responder({"keys": [{**chave, "kid": self.kid, "use": "sig", "alg": "RS256"}]})
        if url == self.configuracao["token_endpoint"]:
            if self.erro_no_token:
                corpo = io.BytesIO(json.dumps(self.erro_no_token).encode())
                raise urllib.error.HTTPError(url, 401, "erro", hdrs={}, fp=corpo)
            return self.responder({"id_token": self.id_token(), "access_token": "acesso", "token_type": "Bearer"})
        if url == self.configuracao.get("userinfo_endpoint"):
            return self.responder(self.usuario)
        raise urllib.error.HTTPError(url, 404, "nada", hdrs={}, fp=io.BytesIO(b""))

    @contextmanager
    def responder(self, valor):
        yield io.BytesIO(json.dumps(valor).encode())

    @contextmanager
    def no_ar(self):
        cache.clear()
        with mock.patch("sso.provedor._abridor.open", side_effect=self.abrir):
            yield self

    def ir(self, resposta):
        """The person goes where Cardume sent them; returns what they bring back."""
        endereco = urlsplit(resposta["Location"])
        self.pedido = {nome: valores[0] for nome, valores in parse_qs(endereco.query).items()}
        return {"code": "codigo-1", "state": self.pedido["state"]}

    def formulario_do_token(self):
        pedido = next(item for item in self.chamadas if item.full_url == self.configuracao["token_endpoint"])
        return {nome: valores[0] for nome, valores in parse_qs(pedido.data.decode()).items()}, pedido


EMAIL_DA_MICROSOFT = "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress"
PERSISTENTE = "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
SHA1 = ("http://www.w3.org/2000/09/xmldsig#rsa-sha1", "http://www.w3.org/2000/09/xmldsig#sha1")
SHA256 = ("http://www.w3.org/2001/04/xmldsig-more#rsa-sha256", "http://www.w3.org/2001/04/xmlenc#sha256")


def certificado(chave):
    nome = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "login.empresa.example")])
    agora = datetime.now(UTC)
    return (
        x509.CertificateBuilder()
        .subject_name(nome)
        .issuer_name(nome)
        .public_key(chave.public_key())
        .serial_number(1)
        .not_valid_before(agora - timedelta(days=1))
        .not_valid_after(agora + timedelta(days=30))
        .sign(chave, hashes.SHA256())
    )


class ProvedorSaml:
    metadados = f"{EMISSOR}/metadados"

    def __init__(self, chave=CHAVE):
        self.emissor = f"{EMISSOR}/saml"
        self.usar(chave)
        self.nome_id, self.formato = "p-1", PERSISTENTE
        self.atributos = {EMAIL_DA_MICROSOFT: "bia@empresa.com.br", "displayName": "Bia Lima"}
        self.pedido = None  # the request the person took to the provider
        self.mudar = {}  # parts of the next response to change
        self.assinar = "assertion"  # what is signed: "assertion", "response" or nothing
        self.algoritmos = SHA256
        self.chamadas = 0

    def usar(self, chave):
        self.chave, self.certificado = chave, certificado(chave)

    def documento(self):
        cru = base64.b64encode(self.certificado.public_bytes(serialization.Encoding.DER)).decode()
        return f"""<?xml version="1.0"?>
<md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata" entityID="{self.emissor}">
  <md:IDPSSODescriptor protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">
    <md:KeyDescriptor use="signing"><ds:KeyInfo xmlns:ds="http://www.w3.org/2000/09/xmldsig#"><ds:X509Data>
      <ds:X509Certificate>{cru}</ds:X509Certificate></ds:X509Data></ds:KeyInfo></md:KeyDescriptor>
    <md:SingleSignOnService Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
      Location="{EMISSOR}/entrar?app=1&amp;x=2"/>
  </md:IDPSSODescriptor>
</md:EntityDescriptor>"""

    @contextmanager
    def no_ar(self):
        def abrir(pedido, timeout=None):
            self.chamadas += 1
            if pedido.full_url != self.metadados:
                raise urllib.error.HTTPError(pedido.full_url, 404, "nada", hdrs={}, fp=io.BytesIO(b""))
            return io.BytesIO(self.documento().encode())

        cache.clear()
        with mock.patch("sso.provedor._abridor.open", side_effect=abrir):
            yield self

    def ir(self, ida):
        """The person goes where Cardume sent them; returns what their browser posts back."""
        endereco = urlsplit(ida["Location"])
        campos = {nome: valores[0] for nome, valores in parse_qs(endereco.query).items()}
        self.destino, self.campos = endereco, campos
        self.pedido = etree.fromstring(zlib.decompress(base64.b64decode(campos["SAMLRequest"]), wbits=-15))
        return {"SAMLResponse": self.resposta(), "RelayState": campos["RelayState"]}

    def _assinar(self, xml):
        chave = self.chave.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        assinado = OneLogin_Saml2_Utils.add_sign(
            xml, chave, self.certificado.public_bytes(serialization.Encoding.PEM), False, *self.algoritmos
        )
        return assinado.decode() if isinstance(assinado, bytes) else assinado

    def resposta(self):
        """The response to the last request, in base64, with the parts in `mudar` in place of the right ones."""
        agora = datetime.now(UTC)
        partes = {
            "emissor": self.emissor,
            "volta": self.pedido.get("AssertionConsumerServiceURL"),
            "publico": self.pedido.findtext("{*}Issuer"),
            "responde": self.pedido.get("ID"),
            "ate": agora + timedelta(minutes=5),
            "status": "Success",
            **self.mudar,
        }
        # what the outside of the message says, when it is not what the assertion says
        por_fora = partes.get("responde_por_fora", partes["responde"])
        hora = "{:%Y-%m-%dT%H:%M:%SZ}".format
        atributos = "".join(
            f'<saml:Attribute Name="{nome}"><saml:AttributeValue>{valor}</saml:AttributeValue></saml:Attribute>'
            for nome, valor in self.atributos.items()
        )
        publico = (
            f"<saml:AudienceRestriction><saml:Audience>{partes['publico']}</saml:Audience></saml:AudienceRestriction>"
            if partes["publico"]
            else ""
        )

        def respondendo(pedido):
            return f'InResponseTo="{pedido}"' if pedido else ""

        assercao = f"""<saml:Assertion xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" ID="_a1" Version="2.0"
 IssueInstant="{hora(agora)}"><saml:Issuer>{partes['emissor']}</saml:Issuer><saml:Subject>
<saml:NameID Format="{self.formato}">{self.nome_id}</saml:NameID>
<saml:SubjectConfirmation Method="urn:oasis:names:tc:SAML:2.0:cm:bearer"><saml:SubjectConfirmationData
 NotOnOrAfter="{hora(partes['ate'])}" Recipient="{partes['volta']}" {respondendo(partes['responde'])}/>
</saml:SubjectConfirmation></saml:Subject><saml:Conditions NotBefore="{hora(agora - timedelta(minutes=5))}"
 NotOnOrAfter="{hora(partes['ate'])}">{publico}</saml:Conditions>
<saml:AuthnStatement AuthnInstant="{hora(agora)}"><saml:AuthnContext><saml:AuthnContextClassRef>urn:oasis:names:tc:SAML:2.0:ac:classes:Password</saml:AuthnContextClassRef></saml:AuthnContext></saml:AuthnStatement>
{f'<saml:AttributeStatement>{atributos}</saml:AttributeStatement>' if atributos else ''}</saml:Assertion>"""
        if self.assinar == "assertion":
            assercao = self._assinar(assercao)
        mensagem = f"""<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" ID="_r1" Version="2.0"
 IssueInstant="{hora(agora)}" Destination="{partes['volta']}" {respondendo(por_fora)}><saml:Issuer
 xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion">{partes['emissor']}</saml:Issuer><samlp:Status><samlp:StatusCode
 Value="urn:oasis:names:tc:SAML:2.0:status:{partes['status']}"/></samlp:Status>{assercao}</samlp:Response>"""
        if self.assinar == "response":
            mensagem = self._assinar(mensagem)
        return base64.b64encode(partes.get("trocar", lambda texto: texto)(mensagem).encode()).decode()
