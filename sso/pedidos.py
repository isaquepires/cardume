"""The sign-ins this browser started and has not finished, kept in its session: a return only counts for one of them,
once, for a few minutes, so nobody can finish in one browser what started in another."""

import secrets
import time

from django.utils.translation import gettext as _

from .identidade import EntradaRecusada

SESSAO = "sso_pedidos"
# how long someone may take at the provider, and how many sign-ins one browser may have open at once
VALIDADE = 10 * 60
MAXIMO = 5


def guardar(request, conta, **dados):
    """Keeps a sign-in and returns its one-time name (`state`, or SAML's RelayState)."""
    agora = int(time.time())
    pedidos = {
        chave: pedido
        for chave, pedido in request.session.get(SESSAO, {}).items()
        if agora - pedido["quando"] < VALIDADE
    }
    for antigo in sorted(pedidos, key=lambda chave: pedidos[chave]["quando"])[: -(MAXIMO - 1)]:
        del pedidos[antigo]
    estado = secrets.token_urlsafe(32)
    pedidos[estado] = {
        "conta": conta.pk,
        "cliente": conta.cliente,
        "emissor": conta.emissor,
        "quando": agora,
        **dados,
    }
    request.session[SESSAO] = pedidos
    return estado


def conhecido(request, estado):
    return estado in request.session.get(SESSAO, {})


def tirar(request, conta, estado):
    """The sign-in this return belongs to, taken out of the session."""
    pedidos = request.session.get(SESSAO, {})
    pedido = pedidos.pop(estado, None)
    if pedido is not None:
        request.session[SESSAO] = pedidos
    if (
        pedido is None
        or int(time.time()) - pedido["quando"] >= VALIDADE
        or (pedido["conta"], pedido["cliente"], pedido["emissor"]) != (conta.pk, conta.cliente, conta.emissor)
    ):
        raise EntradaRecusada(_("Este pedido de entrada venceu ou já foi usado. Comece de novo."))
    return pedido
