from django.conf import settings

from .marca import marca_da


def organizacao(request):
    """Makes the request's organization and member (set by `com_organizacao`) available to the templates."""
    return {
        "organizacao": getattr(request, "organizacao", None),
        "membro": getattr(request, "membro", None),
    }


def marca(request):
    """The brand of the page: the organization's, or the installation's (see organizacoes/marca.py); and whether this
    installation lets anyone create an account."""
    return {
        "marca": marca_da(getattr(request, "organizacao", None), getattr(request, "organizacao_do_dominio", None)),
        "cadastro_aberto": settings.CADASTRO_ABERTO,
    }
