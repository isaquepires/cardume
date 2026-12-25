"""Signing in through an OpenID Connect provider (Google, Microsoft Entra ID, Okta, Keycloak...): the authorization
code flow with PKCE. The person goes to the provider with a one-time `state` and comes back with a code, which
the server exchanges for an ID token whose signature, issuer, audience, validity and nonce are checked here."""

import base64
import hashlib
import json
import logging
import re
import secrets
import time
import urllib.error
import urllib.request
from urllib.parse import quote_plus, urlencode, urlsplit

import jwt
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils.crypto import constant_time_compare
from django.utils.translation import gettext as _

from modulos.rede import DestinoRecusado, Saida

from .identidade import EntradaRecusada, Identidade
from .models import ContaDaEmpresa

logger = logging.getLogger(__name__)

EMISSOR_DO_GOOGLE = "https://accounts.google.com"
EMISSOR_DA_MICROSOFT = "https://login.microsoftonline.com/{diretorio}/v2.0"
# signatures made with the provider's private key only: "none" and the ones made with a shared secret stay out
ALGORITMOS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"]
TEMPO_LIMITE = 10
TAMANHO_MAXIMO = 1024 * 1024
# how long the provider's addresses and keys are kept before being read again
VALIDADE_DO_CACHE = 60 * 60
# a key the cache does not know makes the keys be read again, at most this often
ESPERA_POR_CHAVES = 60
# how long someone may take at the provider, and how many sign-ins one browser may have open at once
VALIDADE_DO_PEDIDO = 10 * 60
MAXIMO_DE_PEDIDOS = 5
PEDIDOS = "sso_pedidos"
FOLGA_DO_RELOGIO = 60

saida = Saida("SSO_REDE_INTERNA")
_abridor = saida.abridor()


class FalhaDoProvedor(Exception):
    """The provider did not answer as it should; the message says how."""


def _chamar(url, campos=None, cabecalhos=None):
    """GETs the URL, or POSTs the form fields to it, and returns the JSON object it answers."""
    dados = urlencode(campos).encode() if campos is not None else None
    try:
        saida.verificar(url)
        pedido = urllib.request.Request(url, data=dados, headers={"Accept": "application/json", **(cabecalhos or {})})
        with _abridor.open(pedido, timeout=TEMPO_LIMITE) as resposta:
            texto = resposta.read(TAMANHO_MAXIMO + 1)
    except urllib.error.HTTPError as erro:
        raise FalhaDoProvedor(f"HTTP {erro.code}: {_motivo(erro)}") from None
    except DestinoRecusado as recusa:
        raise FalhaDoProvedor(f"{urlsplit(url).hostname}: {recusa}") from None
    except (urllib.error.URLError, OSError, ValueError) as erro:
        raise FalhaDoProvedor(f"{urlsplit(url).hostname}: {getattr(erro, 'reason', erro)}") from None
    if len(texto) > TAMANHO_MAXIMO:
        raise FalhaDoProvedor(f"{url}: too long an answer")
    try:
        valor = json.loads(texto)
    except ValueError:
        valor = None
    if not isinstance(valor, dict):
        raise FalhaDoProvedor(f"{url}: not a JSON object")
    return valor


def _motivo(erro):
    # OAuth's own error body: {"error": "invalid_client", "error_description": "..."}
    try:
        corpo = json.loads(erro.read(10_000))
        return f"{corpo.get('error', '')} {corpo.get('error_description', '')}".strip()[:300]
    except (ValueError, AttributeError, OSError):
        return ""


def _chave_do_cache(nome, emissor):
    return f"sso:{nome}:{hashlib.sha256(emissor.encode()).hexdigest()}"


def configuracao(emissor):
    """The provider's addresses, which it publishes under its own (OpenID Connect Discovery)."""
    guardada = cache.get(_chave_do_cache("configuracao", emissor))
    if guardada:
        return guardada
    lida = _chamar(emissor.rstrip("/") + "/.well-known/openid-configuration")
    if lida.get("issuer") != emissor:
        raise FalhaDoProvedor(f"issuer: {str(lida.get('issuer'))[:200]!r} != {emissor!r}")
    faltam = [
        campo
        for campo in ("authorization_endpoint", "token_endpoint", "jwks_uri")
        if not isinstance(lida.get(campo), str)
    ]
    if faltam:
        raise FalhaDoProvedor(f"missing: {', '.join(faltam)}")
    # the person's browser goes to this one, so only its form is checked
    if urlsplit(lida["authorization_endpoint"]).scheme not in ("https", "http" if saida.rede_interna else "https"):
        raise FalhaDoProvedor("authorization_endpoint: not https")
    cache.set(_chave_do_cache("configuracao", emissor), lida, VALIDADE_DO_CACHE)
    return lida


def esquecer(emissor):
    """Drops what was kept about the provider, for when its setup is saved or tested."""
    cache.delete_many([_chave_do_cache(nome, emissor) for nome in ("configuracao", "chaves", "chaves_lidas")])


def _chaves(emissor, endereco, de_novo=False):
    guardadas = cache.get(_chave_do_cache("chaves", emissor))
    if guardadas and not (de_novo and cache.add(_chave_do_cache("chaves_lidas", emissor), True, ESPERA_POR_CHAVES)):
        return guardadas
    lidas = _chamar(endereco)
    cache.set(_chave_do_cache("chaves", emissor), lidas, VALIDADE_DO_CACHE)
    return lidas


def _chave(emissor, endereco, cabecalho):
    """The provider's public key that signed the token, or None."""
    for de_novo in (False, True):
        try:
            conjunto = jwt.PyJWKSet.from_dict(_chaves(emissor, endereco, de_novo))
        except jwt.PyJWTError as erro:
            raise FalhaDoProvedor(f"jwks: {erro}") from None
        chaves = [chave for chave in conjunto.keys if chave.public_key_use in (None, "sig")]
        if cabecalho.get("kid"):
            chaves = [chave for chave in chaves if chave.key_id == cabecalho["kid"]]
        if len(chaves) == 1:
            return chaves[0]
    return None


def comecar(request, conta, endereco_de_volta, *, proximo="", teste=False, email="", outra=False):
    """Keeps the sign-in's one-time values in the session and returns the provider's address to go to. With outra, the
    person picks an account there, instead of coming back with the one the provider remembers."""
    provedor = configuracao(conta.emissor)
    state, nonce, verificador = (secrets.token_urlsafe(32) for _i in range(3))
    agora = int(time.time())
    pedidos = {
        chave: pedido
        for chave, pedido in request.session.get(PEDIDOS, {}).items()
        if agora - pedido["quando"] < VALIDADE_DO_PEDIDO
    }
    for antigo in sorted(pedidos, key=lambda chave: pedidos[chave]["quando"])[: -(MAXIMO_DE_PEDIDOS - 1)]:
        del pedidos[antigo]
    pedidos[state] = {
        "conta": conta.pk,
        "cliente": conta.cliente,
        "emissor": conta.emissor,
        "nonce": nonce,
        "verificador": verificador,
        "volta": endereco_de_volta,
        "proximo": proximo,
        "teste": teste,
        "quando": agora,
    }
    request.session[PEDIDOS] = pedidos
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    campos = {
        "response_type": "code",
        "client_id": conta.cliente,
        "redirect_uri": endereco_de_volta,
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": desafio,
        "code_challenge_method": "S256",
    }
    if email:
        campos["login_hint"] = email
    if conta.tipo == ContaDaEmpresa.Tipo.GOOGLE and len(conta.dominios) == 1:
        # Google then offers only the accounts of the company's domain
        campos["hd"] = next(iter(conta.dominios))
    if outra:
        # every provider knows "login"; Google and Microsoft also show the accounts to choose from
        campos["prompt"] = "login" if conta.tipo == ContaDaEmpresa.Tipo.OIDC else "select_account"
    endereco = provedor["authorization_endpoint"]
    return f"{endereco}{'&' if '?' in endereco else '?'}{urlencode(campos)}"


def tirar_pedido(request, conta):
    """The sign-in this return belongs to, taken out of the session: each one is good for a single return."""
    pedidos = request.session.get(PEDIDOS, {})
    pedido = pedidos.pop(request.GET.get("state", ""), None)
    request.session[PEDIDOS] = pedidos
    if (
        pedido is None
        or int(time.time()) - pedido["quando"] >= VALIDADE_DO_PEDIDO
        or (pedido["conta"], pedido["cliente"], pedido["emissor"]) != (conta.pk, conta.cliente, conta.emissor)
    ):
        raise EntradaRecusada(_("Este pedido de entrada venceu ou já foi usado. Comece de novo."))
    return pedido


def terminar(request, conta, pedido):
    """Exchanges the code the person brought back and returns who they are, as the provider says (`Identidade`)."""
    erro = request.GET.get("error", "")
    if erro:
        logger.info("Company sign-in refused by the provider of %s: %s", conta.organizacao.slug, erro[:100])
        detalhe = f"{erro} {request.GET.get('error_description', '')}".strip()[:300]
        if erro == "access_denied":
            raise EntradaRecusada(_("O provedor da empresa não autorizou a entrada."), detalhe)
        raise EntradaRecusada(_("O provedor da empresa respondeu com um erro."), detalhe)
    if request.GET.get("iss", conta.emissor) != conta.emissor:
        raise EntradaRecusada(_("A resposta não veio do provedor da empresa."))
    try:
        provedor = configuracao(conta.emissor)
        resposta = _trocar_codigo(conta, provedor, request.GET.get("code", ""), pedido)
        dados = _ler_id_token(conta, provedor, resposta.get("id_token"), pedido["nonce"])
        if not dados.get("email") and provedor.get("userinfo_endpoint") and resposta.get("access_token"):
            # some providers keep the ID token short and give the email only here
            dados = {**_dados_da_pessoa(provedor, resposta["access_token"], dados["sub"]), **dados}
    except FalhaDoProvedor as falha:
        logger.warning("Company sign-in failed for %s: %s", conta.organizacao.slug, falha)
        raise EntradaRecusada(_("Não deu para confirmar a entrada com o provedor da empresa."), str(falha)) from None
    except jwt.PyJWTError as falha:
        logger.warning("Company sign-in refused for %s: %s: %s", conta.organizacao.slug, type(falha).__name__, falha)
        raise EntradaRecusada(
            _("A resposta do provedor da empresa não passou na conferência."), f"{type(falha).__name__}: {falha}"
        ) from None
    return _identidade(conta, dados)


def _trocar_codigo(conta, provedor, codigo, pedido):
    campos = {
        "grant_type": "authorization_code",
        "code": codigo,
        "redirect_uri": pedido["volta"],
        "code_verifier": pedido["verificador"],
    }
    cabecalhos = {}
    if "client_secret_post" in (provedor.get("token_endpoint_auth_methods_supported") or []):
        campos |= {"client_id": conta.cliente, "client_secret": conta.segredo}
    else:
        # the default when the provider does not say
        credencial = f"{quote_plus(conta.cliente)}:{quote_plus(conta.segredo)}"
        cabecalhos["Authorization"] = "Basic " + base64.b64encode(credencial.encode()).decode()
    return _chamar(provedor["token_endpoint"], campos, cabecalhos)


def _ler_id_token(conta, provedor, id_token, nonce):
    if not isinstance(id_token, str):
        raise FalhaDoProvedor("no id_token in the answer")
    cabecalho = jwt.get_unverified_header(id_token)
    chave = _chave(conta.emissor, provedor["jwks_uri"], cabecalho)
    if chave is None:
        raise jwt.InvalidKeyError("no key of the provider matches the token")
    dados = jwt.decode(
        id_token,
        chave.key,
        algorithms=[algoritmo for algoritmo in ALGORITMOS if chave.algorithm_name in (None, algoritmo)],
        audience=conta.cliente,
        issuer=conta.emissor,
        leeway=FOLGA_DO_RELOGIO,
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )
    if not constant_time_compare(str(dados.get("nonce", "")), nonce):
        raise jwt.InvalidTokenError("the nonce is not this sign-in's")
    if dados.get("azp", conta.cliente) != conta.cliente:
        raise jwt.InvalidTokenError("the token was made for another client")
    return dados


def _dados_da_pessoa(provedor, token, identificador):
    dados = _chamar(provedor["userinfo_endpoint"], cabecalhos={"Authorization": f"Bearer {token}"})
    if dados.get("sub") != identificador:
        raise FalhaDoProvedor("userinfo: another person's")
    return dados


def _identidade(conta, dados):
    email = str(dados.get("email") or "")
    if conta.tipo == ContaDaEmpresa.Tipo.MICROSOFT and not email:
        # an account without a mailbox has no email; its sign-in name has the form of one
        email = str(dados.get("preferred_username") or "")
    email = email.strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise EntradaRecusada(_("O provedor da empresa não informou o seu e-mail.")) from None
    if str(dados.get("email_verified", True)).lower() != "true":
        raise EntradaRecusada(_("O provedor da empresa diz que o e-mail %(email)s não foi confirmado.") % {"email": email})
    if conta.tipo == ContaDaEmpresa.Tipo.GOOGLE and str(dados.get("hd", "")).lower() not in conta.dominios:
        # anyone may open a Google account with an address of the company; only the company's own accounts carry `hd`
        raise EntradaRecusada(
            _("%(email)s não é uma conta do Google Workspace da empresa.") % {"email": email}
        )
    nome = str(dados.get("name") or "").strip()
    if not nome:
        nome = " ".join(str(dados.get(campo) or "") for campo in ("given_name", "family_name")).strip()
    return Identidade(identificador=str(dados["sub"])[:255], email=email, nome=re.sub(r"\s+", " ", nome)[:150])
