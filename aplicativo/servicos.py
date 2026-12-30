"""The organization's app: its name, its icons and the manifest that tells the phone about them."""

import hashlib

from django.core import signing
from django.db import transaction
from django.urls import reverse
from django.utils.translation import get_language
from django.utils.translation import gettext as _

from modulos.registro import ligado
from organizacoes import auditoria
from organizacoes.marca import COR_PADRAO, marca_da
from organizacoes.models import Logo, Organizacao

from . import icones
from .models import Aplicativo

FUNDO = "#f1f5f8"  # the pages' background (--fundo), shown while the app opens
_assinatura = signing.Signer(salt="aplicativo")


def chave(organizacao):
    """The part of the app's addresses that stands for the organization. Phones ask for the manifest and the icons
    without saying who is signed in, so they are open to whoever has the address, which only the organization's own
    pages give: it is signed, and guessing the number of another one does not tell that it exists."""
    return _assinatura.sign(str(organizacao.pk)).replace(":", "-", 1)


def da_chave(valor):
    """The organization of a `chave`, with the module on, or None."""
    try:
        pk = _assinatura.unsign(valor.replace("-", ":", 1))
    except signing.BadSignature:
        return None
    organizacao = Organizacao.objects.select_related("plano").filter(pk=pk).first()
    return organizacao if organizacao is not None and ligado(organizacao, "aplicativo") else None


def aplicativo_de(organizacao):
    """Every page asks for this, so the icon itself stays in the database until someone reads it."""
    return Aplicativo.objects.defer("icone").filter(organizacao=organizacao).first() or Aplicativo(organizacao=organizacao)


def cor_do_aplicativo(organizacao):
    return marca_da(organizacao).cor or COR_PADRAO


def versao(organizacao, aplicativo=None):
    """Changes whenever the icons would, so each address of an icon can be kept by the browser for good."""
    aplicativo = aplicativo or aplicativo_de(organizacao)
    partes = (organizacao.nome, cor_do_aplicativo(organizacao), organizacao.versao_do_logo, aplicativo.versao_do_icone)
    return hashlib.sha256("\n".join(map(str, partes)).encode()).hexdigest()[:12]


def endereco_do_icone(organizacao, lado, mascara=False, aplicativo=None):
    nome = "aplicativo-geral:icone_com_margem" if mascara else "aplicativo-geral:icone"
    return reverse(nome, args=[chave(organizacao), versao(organizacao, aplicativo), lado])


def icone(organizacao, lado, mascara=False):
    logo = Logo.objects.filter(organizacao=organizacao).first() if organizacao.versao_do_logo else None
    return icones.desenhar(
        lado=lado,
        mascara=mascara,
        icone=aplicativo_de(organizacao).icone,
        logo=logo.conteudo if logo is not None else None,
        nome=organizacao.nome,
        cor=cor_do_aplicativo(organizacao),
    )


def manifesto(organizacao):
    """The web app manifest, in the active language. The app opens on the organization's dashboard and covers the
    whole site, since signing in and the account are outside the organization's pages."""
    aplicativo = aplicativo_de(organizacao)

    def icone_de(lado, mascara=False):
        return {
            "src": endereco_do_icone(organizacao, lado, mascara, aplicativo),
            "sizes": f"{lado}x{lado}",
            "type": "image/png",
            "purpose": "maskable" if mascara else "any",
        }

    return {
        # what the phone knows the app by, whatever else changes
        "id": f"/?aplicativo={organizacao.pk}",
        "name": organizacao.nome,
        "short_name": aplicativo.nome_curto or organizacao.nome,
        "lang": get_language(),
        "start_url": reverse("trabalho:painel", args=[organizacao.slug]),
        "scope": "/",
        "display": "standalone",
        "theme_color": cor_do_aplicativo(organizacao),
        "background_color": FUNDO,
        "icons": [icone_de(192), icone_de(512), icone_de(192, True), icone_de(512, True)],
        "shortcuts": [
            {"name": _("Minhas tarefas"), "url": reverse("trabalho:tarefas", args=[organizacao.slug])},
            {"name": _("Fluxos"), "url": reverse("trabalho:fluxos", args=[organizacao.slug])},
        ],
    }


@transaction.atomic
def configurar(organizacao, *, nome_curto, icone=None, remover_icone=False, por):
    """`icone` is the PNG `icones.preparar` gave; None keeps the one there is."""
    aplicativo = aplicativo_de(organizacao)
    mudou = nome_curto != aplicativo.nome_curto
    aplicativo.nome_curto = nome_curto
    if icone is not None or remover_icone:
        aplicativo.icone = icone
        # never back to a number already used: the browsers keep each address for good
        aplicativo.versao_do_icone += 1
        mudou = True
    if mudou:
        aplicativo.save()
        auditoria.registrar(organizacao, "aplicativo_configurado", por)
    return aplicativo
