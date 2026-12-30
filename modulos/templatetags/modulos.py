from django import template
from django.template.loader import render_to_string
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from modulos import registro
from modulos.icones import ICONES
from modulos.registro import ligados, ligados_no_fluxo

register = template.Library()


def _partes(context, lugar, fluxo=None):
    organizacao = context.get("organizacao")
    if organizacao is None:
        return []
    dados = context.flatten()
    modulos = ligados_no_fluxo(fluxo) if fluxo is not None else ligados(organizacao)
    return [
        # rendered templates are safe; strip() returns a plain string, so mark it again
        mark_safe(render_to_string(modulo.paineis[lugar], dados, request=context.get("request")).strip())
        for modulo in modulos
        if lugar in modulo.paineis
    ]


@register.simple_tag(takes_context=True)
def paineis(context, lugar, fluxo=None):
    """Renders, in this place of the page, the panels of the modules turned on in the organization; given a flow,
    only those not turned off in it. A panel that renders nothing (its module's permission is missing...) leaves
    nothing, so `{% paineis "lugar" as nome %}` tells whether any module has something to show there."""
    return format_html_join("\n", "{}", ((parte,) for parte in _partes(context, lugar, fluxo) if parte))


@register.simple_tag(takes_context=True)
def lista_de_paineis(context, lugar):
    """The same panels as a list, for a page that lays them out in columns. A panel with nothing to show is an empty
    text in it, so the others keep their column when it comes and goes."""
    return _partes(context, lugar)


@register.simple_tag
def icone(desenho, classe=""):
    """An icon (see modulos/icones.py), by its name or by the drawing itself, as modules give theirs. It says nothing
    to screen readers: the text beside it, or the button's label, does."""
    return format_html(
        '<svg class="icone {}" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="{}"/></svg>',
        classe,
        ICONES.get(desenho, desenho),
    )


@register.simple_tag(takes_context=True)
def entradas(context):
    """The other ways to sign in the modules offer, as `(title, url)` pairs, for the sign-in page."""
    return list(registro.entradas(context["request"]))
