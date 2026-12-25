"""Where the server may connect to on someone's word. A webhook, or a company's sign-in provider, is an address an
organization's admin types and Cardume's own server calls, so an address on its internal network (the database, a
cloud's metadata service, the router) could be reached through it. Unless the installation allows it, only public
addresses over HTTPS are accepted, checked when the address is saved and again when each request connects."""

import http.client
import ipaddress
import socket
import urllib.request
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
            raise DestinoRecusado(_("O endereço aponta para uma rede interna, que o servidor não chama."))
    if not ips:
        raise DestinoRecusado(_("Não encontrei esse endereço."))
    return ips[0]


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    # a redirect could lead to an address the check refused: it counts as a failure
    def redirect_request(self, *args, **kwargs):
        return None


class Saida:
    """The way out for one kind of request. `liberacao` is the name of the setting that, when True, lets it reach the
    internal network too, over HTTP as well."""

    def __init__(self, liberacao):
        self.liberacao = liberacao

    @property
    def rede_interna(self):
        return getattr(settings, self.liberacao)

    def verificar(self, url):
        try:
            partes = urlsplit(url)
            porta = partes.port
        except ValueError:
            raise DestinoRecusado(_("Endereço inválido.")) from None
        if partes.scheme != "https" and not (self.rede_interna and partes.scheme == "http"):
            raise DestinoRecusado(_("O endereço precisa começar com https://."))
        if not partes.hostname:
            raise DestinoRecusado(_("Endereço inválido."))
        if not self.rede_interna:
            ip_permitido(partes.hostname, porta or 443)

    def conectar(self, endereco, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, *args, **kwargs):
        """Opens the connection to the address the check approved, not to whatever the name resolves to a moment
        later, so a name that changes its answer between the two (DNS rebinding) cannot lead inside."""
        host, porta = endereco
        if not self.rede_interna:
            endereco = (ip_permitido(host, porta), porta)
        return socket.create_connection(endereco, timeout, source_address)

    def abridor(self):
        """A urllib opener that connects through `conectar`, without following redirects or using a proxy from the
        environment (the check must see the address the request really goes to)."""
        conectar = self.conectar

        class Conexao(http.client.HTTPSConnection):
            # the certificate is still checked against the name
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self._create_connection = conectar

        class Https(urllib.request.HTTPSHandler):
            def https_open(self, req):
                return self.do_open(Conexao, req, context=self._context)

        return urllib.request.build_opener(urllib.request.ProxyHandler({}), Https, _SemRedirecionar)
