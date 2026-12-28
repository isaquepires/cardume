from urllib.parse import urlsplit

from allauth.account.adapter import DefaultAccountAdapter
from django.conf import settings
from django.urls import Resolver404, resolve

from organizacoes.models import Convite


def convite_do_pedido(request):
    """The pending invitation the person came from (its page sends them to the sign-up with itself as `next`)."""
    proximo = request.POST.get("next") or request.GET.get("next") or ""
    try:
        achado = resolve(urlsplit(proximo).path)
    except (Resolver404, ValueError):
        return None
    if achado.view_name != "convite":
        return None
    return Convite.objects.pendentes().filter(chave=achado.kwargs["chave"]).first()


class Adaptador(DefaultAccountAdapter):
    """With CADASTRO_ABERTO=False, only whoever has an invitation signs up, and with its email (`CadastroForm`)."""

    def is_open_for_signup(self, request):
        return settings.CADASTRO_ABERTO or convite_do_pedido(request) is not None
