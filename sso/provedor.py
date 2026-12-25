"""Calls to the companies' providers, whatever the protocol."""

import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from modulos.rede import DestinoRecusado, Saida

TEMPO_LIMITE = 10
TAMANHO_MAXIMO = 1024 * 1024
# keys the provider changed make what it publishes be read again, at most this often (seconds)
ESPERA_POR_CHAVES = 60

saida = Saida("SSO_REDE_INTERNA")
_abridor = saida.abridor()


class FalhaDoProvedor(Exception):
    """The provider did not answer as it should; the message says how."""


def chamar(url, dados=None, cabecalhos=None):
    """GETs the URL, or POSTs the data to it, and returns the bytes it answers."""
    try:
        saida.verificar(url)
        pedido = urllib.request.Request(url, data=dados, headers=cabecalhos or {})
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
    return texto


def _motivo(erro):
    # OAuth's own error body: {"error": "invalid_client", "error_description": "..."}
    try:
        corpo = json.loads(erro.read(10_000))
        return f"{corpo.get('error', '')} {corpo.get('error_description', '')}".strip()[:300]
    except (ValueError, AttributeError, OSError):
        return ""


def conferir_endereco_de_entrada(url, campo):
    """The person's browser is who goes to this address, so only its form is checked."""
    if urlsplit(url).scheme not in ("https", "http" if saida.rede_interna else "https"):
        raise FalhaDoProvedor(f"{campo}: not https")
