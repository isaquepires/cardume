"""Own domains: with DOMINIOS_PROPRIOS, each organization can also answer at its own address, with its brand from the
sign-in page on (see docs/ARCHITECTURE.md, "Brand and white-label")."""

from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import Http404, HttpResponse
from django.http.request import split_domain_port, validate_host
from django.urls import reverse

from .models import Organizacao


def endereco(organizacao, caminho):
    """The absolute address of a page, for what goes out with no request at hand (emails, webhooks): on the
    organization's own domain when it has one."""
    base = settings.ENDERECO_DO_SITE
    if organizacao.dominio and settings.DOMINIOS_PROPRIOS:
        base = f"{base.split('://', 1)[0]}://{organizacao.dominio}"
    return base + caminho


# Caddy asks this address before getting a certificate for a domain (deploy/Caddyfile)
CONSULTA_DO_CADDY = "/dominios/permitido/"


class DominioDaOrganizacao:
    """Takes the place of Django's ALLOWED_HOSTS check when DOMINIOS_PROPRIOS is on (ALLOWED_HOSTS is then "*"): a
    request is accepted on the installation's hosts (HOSTS_DA_INSTALACAO) and on the organizations' domains. On an
    organization's domain, `request.organizacao_do_dominio` is that organization, and the installation's admin does
    not exist there: it covers every organization, and the domain's DNS is in someone else's hands."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.organizacao_do_dominio = None
        if settings.DOMINIOS_PROPRIOS and request.path != CONSULTA_DO_CADDY:
            dominio, _porta = split_domain_port(request.get_host())
            if not validate_host(dominio, settings.HOSTS_DA_INSTALACAO):
                request.organizacao_do_dominio = Organizacao.objects.filter(dominio=dominio).first() if dominio else None
                if request.organizacao_do_dominio is None:
                    raise DisallowedHost(f"Unknown host {dominio!r}: not an installation host nor an organization's domain.")
                if request.path.startswith(reverse("admin:index")):
                    raise Http404
        return self.get_response(request)


def dominio_permitido(request):
    """200 if Caddy may get a certificate for the domain, 404 otherwise."""
    dominio = request.GET.get("domain", "").strip().lower()
    if settings.DOMINIOS_PROPRIOS and dominio and Organizacao.objects.filter(dominio=dominio).exists():
        return HttpResponse("ok", content_type="text/plain")
    raise Http404
