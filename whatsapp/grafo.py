"""The calls to Meta's Graph API, where the WhatsApp Business Platform (Cloud API) lives. Everything goes to
settings.WHATSAPP_API, whose address carries the version."""

import hashlib
import hmac
import http.client
import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext as _

from modulos.rede import DestinoRecusado, Saida

from .erros import TOKEN_RECUSADO, explicar
from .models import Conta

TEMPO_LIMITE = 15


class Recusa(Exception):
    """Meta did not do what was asked, or did not answer. `codigo` is its error code and `detalhe` its own words, when
    it answered; `incerta` tells the request left and no answer came, so it may have been done all the same."""

    def __init__(self, mensagem, codigo=None, detalhe="", incerta=False):
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.codigo = codigo
        self.detalhe = detalhe
        self.incerta = incerta


# only Meta's public addresses, without redirects, which would carry the token along
saida = Saida("WHATSAPP_REDE_INTERNA")
_abridor = saida.abridor()


def _abrir(conta, endereco, metodo="GET", corpo=None):
    try:
        saida.verificar(endereco)
    except DestinoRecusado as recusa:
        raise Recusa(str(recusa)) from None
    cabecalhos = {"Authorization": f"Bearer {conta.token}", "User-Agent": "Cardume-WhatsApp/1"}
    dados = None
    if corpo is not None:
        dados = json.dumps(corpo, ensure_ascii=False).encode()
        cabecalhos["Content-Type"] = "application/json"
    pedido = urllib.request.Request(endereco, data=dados, method=metodo, headers=cabecalhos)
    return _abridor.open(pedido, timeout=TEMPO_LIMITE)


def _ler_erro(conta, erro):
    try:
        problema = json.loads(erro.read(100_000))["error"]
        codigo = int(problema["code"])
        detalhe = (problema.get("error_data") or {}).get("details") or problema.get("message") or ""
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        return Recusa(_("O WhatsApp respondeu com o erro %(status)s.") % {"status": erro.code})
    if codigo in TOKEN_RECUSADO and conta.pk:
        Conta.objects.filter(pk=conta.pk).update(token_recusado_em=timezone.now())
    detalhe = str(detalhe)[:200]
    return Recusa(explicar(codigo, detalhe), codigo, detalhe)


def _prova(conta):
    """What shows Meta that the token is in the hands of the app it belongs to: an app may refuse calls without it,
    and a wrong app secret shows up on the first call."""
    return hmac.new(conta.segredo.encode(), conta.token.encode(), hashlib.sha256).hexdigest()


def pedir(conta, metodo, caminho, corpo=None, **parametros):
    """Calls the API and returns the answer's JSON. Raises Recusa."""
    parametros["appsecret_proof"] = _prova(conta)
    endereco = f"{settings.WHATSAPP_API}/{caminho}?{urllib.parse.urlencode(parametros)}"
    try:
        with _abrir(conta, endereco, metodo, corpo) as resposta:
            dados = json.loads(resposta.read())
    except urllib.error.HTTPError as erro:
        raise _ler_erro(conta, erro) from None
    except DestinoRecusado as recusa:
        raise Recusa(str(recusa)) from None
    except urllib.error.URLError:
        raise Recusa(_("Não consegui falar com o WhatsApp. Tente de novo em instantes.")) from None
    except (OSError, http.client.HTTPException, ValueError):
        dados = None
    if not isinstance(dados, dict):
        raise Recusa(_("O WhatsApp não respondeu a tempo."), incerta=True)
    if conta.token_recusado_em:
        conta.token_recusado_em = None
        Conta.objects.filter(pk=conta.pk).update(token_recusado_em=None)
    return dados


class GrandeDemais(Exception):
    def __init__(self, tamanho):
        super().__init__(tamanho)
        self.tamanho = tamanho


def baixar(conta, midia_id, maximo):
    """The bytes and the type of a photo, audio or document someone sent. Raises Recusa, or GrandeDemais without
    downloading what passes `maximo`."""
    sobre = pedir(conta, "GET", urllib.parse.quote(midia_id, safe=""), phone_number_id=conta.numero_id)
    try:
        tamanho = int(sobre.get("file_size") or 0)
    except (TypeError, ValueError):
        tamanho = 0
    if tamanho > maximo:
        raise GrandeDemais(tamanho)
    try:
        # the address works for five minutes, and only with the token
        with _abrir(conta, str(sobre.get("url") or "")) as resposta:
            dados = resposta.read(maximo + 1)
    except (OSError, http.client.HTTPException, ValueError):
        raise Recusa(_("Não consegui baixar o arquivo do WhatsApp.")) from None
    if len(dados) > maximo:
        raise GrandeDemais(len(dados))
    return dados, str(sobre.get("mime_type") or "")
