"""Signing in through a SAML 2.0 provider. The person goes to it with a request (HTTP-Redirect) and their browser
brings back a signed response (HTTP-POST), checked here against the certificates in the provider's metadata."""

import base64
import logging
import secrets
import zlib
from datetime import UTC, datetime
from urllib.parse import urlencode, urlsplit
from xml.sax.saxutils import escape, quoteattr

import xmlsec
from cryptography import x509
from django.core.cache import cache
from django.utils.translation import gettext as _
from lxml import etree
from onelogin.saml2.constants import OneLogin_Saml2_Constants as Constantes
from onelogin.saml2.errors import OneLogin_Saml2_Error, OneLogin_Saml2_ValidationError
from onelogin.saml2.idp_metadata_parser import OneLogin_Saml2_IdPMetadataParser
from onelogin.saml2.response import OneLogin_Saml2_Response
from onelogin.saml2.settings import OneLogin_Saml2_Settings
from onelogin.saml2.xml_utils import OneLogin_Saml2_XML

from . import pedidos
from .identidade import EntradaRecusada, Identidade
from .provedor import ESPERA_POR_CHAVES, FalhaDoProvedor, chamar, conferir_endereco_de_entrada

logger = logging.getLogger(__name__)

ERROS = (OneLogin_Saml2_Error, OneLogin_Saml2_ValidationError, etree.LxmlError, xmlsec.Error, ValueError)
# the names providers give the same things: plain ones, Microsoft's claims and the LDAP ones (as OIDs)
EMAIL = (
    "email",
    "mail",
    "emailaddress",
    "email_address",
    "user.email",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress",
    "urn:oid:0.9.2342.19200300.100.1.3",
    "urn:oid:1.2.840.113549.1.9.1",
)
NOME = (
    "displayname",
    "http://schemas.microsoft.com/identity/claims/displayname",
    "urn:oid:2.16.840.1.113730.3.1.241",
    "cn",
    "urn:oid:2.5.4.3",
)
PRIMEIRO_NOME = (
    "givenname",
    "firstname",
    "first_name",
    "user.firstname",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/givenname",
    "urn:oid:2.5.4.42",
)
SOBRENOME = (
    "surname",
    "sn",
    "lastname",
    "last_name",
    "user.lastname",
    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/surname",
    "urn:oid:2.5.4.4",
)


def ler_metadados(xml):
    """What the sign-in needs from the provider's metadata document: its name, where people go and the certificates
    its answers are signed with."""
    try:
        idp = OneLogin_Saml2_IdPMetadataParser.parse(xml).get("idp", {})
        certificados = idp.get("x509certMulti", {}).get("signing") or [idp.get("x509cert") or ""]
        for certificado in certificados:
            x509.load_der_x509_certificate(base64.b64decode(certificado))
    except ERROS as erro:
        raise FalhaDoProvedor(f"metadata: {erro or type(erro).__name__}"[:300]) from None
    entrada = idp.get("singleSignOnService", {}).get("url", "")
    if not idp.get("entityId") or not entrada:
        raise FalhaDoProvedor("metadata: no identity provider with the HTTP-Redirect binding")
    conferir_endereco_de_entrada(entrada, "SingleSignOnService")
    return {"emissor": idp["entityId"], "entrada_saml": entrada, "certificados": certificados}


def buscar_metadados(url):
    return ler_metadados(chamar(url))


def _renovar(conta):
    """Reads the provider's metadata again, for the certificates it changed. Returns whether there is news."""
    if not conta.metadados or not cache.add(f"sso:metadados:{conta.pk}", True, ESPERA_POR_CHAVES):
        return False
    try:
        lidos = buscar_metadados(conta.metadados)
    except FalhaDoProvedor as falha:
        logger.warning("Could not read the SAML metadata of %s again: %s", conta.organizacao.slug, falha)
        return False
    if lidos["emissor"] != conta.emissor or lidos["certificados"] == conta.certificados:
        return False
    conta.entrada_saml, conta.certificados = lidos["entrada_saml"], lidos["certificados"]
    conta.save(update_fields=["entrada_saml", "certificados"])
    return True


def esquecer(conta):
    """So a test may read the provider's metadata again."""
    cache.delete(f"sso:metadados:{conta.pk}")


def metadados_do_cardume(identificador, voltas):
    """The document that describes Cardume to the provider, for the ones that set an application up with it."""
    servicos = "".join(
        f'<md:AssertionConsumerService Binding="{Constantes.BINDING_HTTP_POST}" Location={quoteattr(volta)} index="{i}"/>'
        for i, volta in enumerate(voltas)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<md:EntityDescriptor xmlns:md="{Constantes.NS_MD}" entityID={quoteattr(identificador)}>'
        f'<md:SPSSODescriptor AuthnRequestsSigned="false" WantAssertionsSigned="true" '
        f'protocolSupportEnumeration="{Constantes.NS_SAMLP}">{servicos}</md:SPSSODescriptor></md:EntityDescriptor>\n'
    )


def comecar(request, conta, endereco_de_volta, *, proximo="", teste=False, email="", outra=False):
    """Keeps the sign-in in the session and returns the provider's address to go to. With outra, the provider asks who
    it is again."""
    identificador = f"_{secrets.token_hex(20)}"
    estado = pedidos.guardar(
        request, conta, id=identificador, volta=endereco_de_volta, proximo=proximo, teste=teste
    )
    pedido = (
        f'<samlp:AuthnRequest xmlns:samlp="{Constantes.NS_SAMLP}" xmlns:saml="{Constantes.NS_SAML}" '
        f'ID="{identificador}" Version="2.0" IssueInstant="{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}" '
        f"Destination={quoteattr(conta.entrada_saml)} AssertionConsumerServiceURL={quoteattr(endereco_de_volta)} "
        f'ProtocolBinding="{Constantes.BINDING_HTTP_POST}"{" ForceAuthn=\"true\"" if outra else ""}>'
        f"<saml:Issuer>{escape(conta.cliente)}</saml:Issuer>"
        '<samlp:NameIDPolicy AllowCreate="true"/></samlp:AuthnRequest>'
    )
    comprimido = zlib.compress(pedido.encode(), wbits=-15)
    campos = {"SAMLRequest": base64.b64encode(comprimido).decode(), "RelayState": estado}
    return f"{conta.entrada_saml}{'&' if '?' in conta.entrada_saml else '?'}{urlencode(campos)}"


def sem_pedido(resposta):
    """Whether the response answers no request: the provider sent it when the person opened Cardume from its panel."""
    try:
        return not OneLogin_Saml2_XML.to_etree(base64.b64decode(resposta)).get("InResponseTo")
    except ERROS:
        return False


def terminar(request, conta, pedido):
    """Checks the response the person's browser brought and returns who they are, as the provider says."""
    texto = request.POST.get("SAMLResponse", "")
    try:
        try:
            resposta = _conferir(conta, texto, pedido)
        except OneLogin_Saml2_ValidationError as erro:
            if erro.code != OneLogin_Saml2_ValidationError.INVALID_SIGNATURE or not _renovar(conta):
                raise
            resposta = _conferir(conta, texto, pedido)
        return _identidade(resposta)
    except ERROS as erro:
        logger.warning("Company sign-in refused for %s: %s", conta.organizacao.slug, erro)
        if getattr(erro, "code", None) == OneLogin_Saml2_ValidationError.STATUS_CODE_IS_NOT_SUCCESS:
            raise EntradaRecusada(_("O provedor da empresa não autorizou a entrada."), str(erro)[:300]) from None
        raise EntradaRecusada(
            _("A resposta do provedor da empresa não passou na conferência."), str(erro)[:300]
        ) from None


def _conferir(conta, texto, pedido):
    ajustes = OneLogin_Saml2_Settings(
        {
            "strict": True,
            "sp": {
                "entityId": conta.cliente,
                "assertionConsumerService": {"url": pedido["volta"], "binding": Constantes.BINDING_HTTP_POST},
            },
            "idp": {
                "entityId": conta.emissor,
                "singleSignOnService": {"url": conta.entrada_saml, "binding": Constantes.BINDING_HTTP_REDIRECT},
                "x509certMulti": {"signing": conta.certificados},
            },
            "security": {
                # the library refuses a response with neither the message nor the assertion signed, and one made with
                # SHA-1; providers differ on which of the two they sign
                "rejectDeprecatedAlgorithm": True,
                "requestedAuthnContext": False,
                "wantAttributeStatement": False,
                "allowRepeatAttributeName": True,
                "allowSingleLabelDomains": True,
            },
        }
    )
    volta = urlsplit(pedido["volta"])
    resposta = OneLogin_Saml2_Response(ajustes, texto)
    resposta.is_valid(
        {
            "https": "on" if volta.scheme == "https" else "off",
            "http_host": volta.netloc,
            "script_name": volta.path,
            "get_data": {},
            "post_data": {},
        },
        request_id=pedido["id"],
        raise_exceptions=True,
    )
    # what the library lets through when it is missing: who the response is for and which request it answers. The
    # second one is read from the assertion, always covered by the signature
    if conta.cliente not in resposta.get_audiences():
        raise OneLogin_Saml2_ValidationError("the assertion does not name its audience")
    confirmacoes = resposta._query_assertion("/saml:Subject/saml:SubjectConfirmation/saml:SubjectConfirmationData")
    if resposta.get_in_response_to() != pedido["id"] or pedido["id"] not in {
        confirmacao.get("InResponseTo") for confirmacao in confirmacoes
    }:
        raise OneLogin_Saml2_ValidationError("the response does not answer this sign-in's request")
    return resposta


def _identidade(resposta):
    nome_id = resposta.get_nameid_data()
    if nome_id.get("Format") == Constantes.NAMEID_TRANSIENT:
        raise EntradaRecusada(
            _("O provedor da empresa não manda um identificador fixo das pessoas."), "NameID: transient"
        )
    atributos = {
        chave.lower(): valores[0]
        for lidos in (resposta.get_friendlyname_attributes(), resposta.get_attributes())
        for chave, valores in lidos.items()
        if valores and valores[0]
    }

    def valor(nomes):
        return next((str(atributos[nome]) for nome in nomes if nome in atributos), "")

    identificador = nome_id["Value"]
    email = valor(EMAIL) or (identificador if "@" in identificador else "")
    return Identidade.ler(identificador, email, valor(NOME) or f"{valor(PRIMEIRO_NOME)} {valor(SOBRENOME)}")
