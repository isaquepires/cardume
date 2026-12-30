"""White-label: the brand shown on each page, the main color's contrast and the logo's file checks."""

import re
from dataclasses import dataclass

from django.conf import settings
from django.core.exceptions import ValidationError
from django.templatetags.static import static
from django.urls import reverse
from django.utils.translation import gettext as _

COR = re.compile(r"^#[0-9a-f]{6}$")
# the default palette's main color (--agua), for the places that need its value
COR_PADRAO = "#0a6aa6"
# a host name with at least one dot, such as projetos.suaempresa.com.br (international names in their xn-- form)
DOMINIO = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$")
# white text on buttons, and links on the page background (--fundo), need WCAG AA contrast
FUNDOS_DA_COR = ("#ffffff", "#f1f5f8")
CONTRASTE_MINIMO = 4.5
TAMANHO_MAXIMO_DO_LOGO = 256 * 1024
TIPOS_DE_LOGO = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
}


@dataclass(frozen=True)
class Marca:
    nome: str  # the product's name
    titulo: str  # what the site is called in the tab and the top bar: the organization's name on its own domain
    cor: str  # main color (#rrggbb), or empty for the default palette
    icone: str  # the installation's small logo, shown beside a name and as the tab icon
    logo: str  # the organization's logo, which already carries its name; empty when it has none
    codigo_fonte: str


def marca_da(organizacao=None, do_dominio=None):
    """The brand of a page: the organization's, where it set one, over the installation's. On an organization's own
    domain (`do_dominio`), its brand also covers the pages outside it, such as the sign-in."""
    organizacao = organizacao or do_dominio
    tem_logo = organizacao is not None and organizacao.versao_do_logo
    return Marca(
        nome=settings.MARCA_NOME,
        titulo=do_dominio.nome if do_dominio is not None else settings.MARCA_NOME,
        cor=(organizacao.cor if organizacao is not None and organizacao.cor else _cor_da_instalacao()),
        icone=settings.MARCA_LOGO or static("cardume/icone.svg"),
        logo=reverse("logo", args=[organizacao.slug, organizacao.versao_do_logo]) if tem_logo else "",
        codigo_fonte=settings.CODIGO_FONTE,
    )


def _cor_da_instalacao():
    # the system check (checks.py) explains a wrong MARCA_COR; until it is fixed, the default palette stays
    cor = settings.MARCA_COR.strip().lower()
    return cor if COR.match(cor) else ""


def luminancia(cor):
    def canal(valor):
        valor /= 255
        return valor / 12.92 if valor <= 0.04045 else ((valor + 0.055) / 1.055) ** 2.4

    vermelho, verde, azul = (canal(int(cor[i : i + 2], 16)) for i in (1, 3, 5))
    return 0.2126 * vermelho + 0.7152 * verde + 0.0722 * azul


def contraste(cor, outra):
    clara, escura = sorted((luminancia(cor), luminancia(outra)), reverse=True)
    return (clara + 0.05) / (escura + 0.05)


def validar_cor(cor):
    """Returns the color in lowercase (#rrggbb), or raises ValidationError explaining what to change."""
    cor = cor.strip().lower()
    if not COR.match(cor):
        raise ValidationError(_("Use uma cor no formato #rrggbb, como #0a6aa6."))
    if min(contraste(cor, fundo) for fundo in FUNDOS_DA_COR) < CONTRASTE_MINIMO:
        raise ValidationError(
            _("Essa cor é clara demais: o texto branco dos botões e os links ficariam difíceis de ler. Escolha um tom mais escuro.")
        )
    return cor


def validar_dominio(dominio):
    """Validator for an organization's own domain: a host name, without protocol, port or path."""
    if not DOMINIO.match(dominio.strip().lower().rstrip(".")):
        raise ValidationError(_("Escreva só o endereço, como projetos.suaempresa.com.br, sem https:// nem barras."))


def validar_logo(arquivo):
    """Returns (content, type) of an uploaded logo, or raises ValidationError."""
    if arquivo.size > TAMANHO_MAXIMO_DO_LOGO:
        raise ValidationError(_("O logo pode ter até 256 KB."))
    conteudo = arquivo.read()
    for assinatura, tipo in TIPOS_DE_LOGO.items():
        if conteudo.startswith(assinatura):
            return conteudo, tipo
    if conteudo[:4] == b"RIFF" and conteudo[8:12] == b"WEBP":
        return conteudo, "image/webp"
    try:
        texto = conteudo.decode("utf-8-sig").lstrip()
    except UnicodeDecodeError:
        texto = ""
    # an SVG starts with an XML declaration, a comment or the <svg> tag itself; it is served sandboxed (views.logo)
    if re.match(r"^(<\?xml[^>]*>\s*)?(<!--.*?-->\s*)*(<!DOCTYPE svg[^>]*>\s*)?<svg[\s>]", texto, re.S | re.I):
        return conteudo, "image/svg+xml"
    raise ValidationError(_("Envie o logo em PNG, JPEG, WebP ou SVG."))
