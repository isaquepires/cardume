"""Where a webhook may point. Cardume sends the POST from its own server, so an address on its internal network (the
database, a cloud's metadata service, the router) could be reached by anyone who creates a webhook. Unless the
installation allows it (WEBHOOKS_REDE_INTERNA), only public addresses over HTTPS are accepted, checked when the
webhook is saved and again when each delivery connects."""

import ipaddress
import socket
from urllib.parse import urlsplit

from django.conf import settings
from django.utils.translation import gettext as _


class DestinoRecusado(ValueError):
    pass


def ip_permitido(host, porta):
    """Resolves the name and returns one of its addresses to connect to; a name with any address that is not public
    is refused."""
    try:
        enderecos = socket.getaddrinfo(host, porta, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        raise DestinoRecusado(_("Não encontrei esse endereço.")) from None
    ips = [ip for *_resto, (ip, *_porta) in enderecos]
    for ip in ips:
        if not ipaddress.ip_address(ip.split("%", 1)[0]).is_global:
            raise DestinoRecusado(_("O endereço aponta para uma rede interna, que os webhooks não alcançam."))
    if not ips:
        raise DestinoRecusado(_("Não encontrei esse endereço."))
    return ips[0]


def verificar(url):
    partes = urlsplit(url)
    rede_interna = settings.WEBHOOKS_REDE_INTERNA
    if partes.scheme != "https" and not (rede_interna and partes.scheme == "http"):
        raise DestinoRecusado(_("O endereço precisa começar com https://."))
    if not partes.hostname:
        raise DestinoRecusado(_("Endereço inválido."))
    if not rede_interna:
        ip_permitido(partes.hostname, partes.port or 443)


def conectar(endereco, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, *args, **kwargs):
    """Opens the connection of a delivery to the address the check approved, not to whatever the name resolves to a
    moment later, so a name that changes its answer between the two (DNS rebinding) cannot lead inside."""
    host, porta = endereco
    if not settings.WEBHOOKS_REDE_INTERNA:
        endereco = (ip_permitido(host, porta), porta)
    return socket.create_connection(endereco, timeout, source_address)
