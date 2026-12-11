from django import template
from django.template.loader import render_to_string
from django.utils.html import format_html_join

from modulos.registro import ligados, ligados_no_fluxo

register = template.Library()


@register.simple_tag(takes_context=True)
def paineis(context, lugar, fluxo=None):
    """Renders, in this place of the page, the panels of the modules turned on in the organization; given a flow,
    only those not turned off in it."""
    organizacao = context.get("organizacao")
    if organizacao is None:
        return ""
    dados = context.flatten()
    modulos = ligados_no_fluxo(fluxo) if fluxo is not None else ligados(organizacao)
    partes = [
        render_to_string(modulo.paineis[lugar], dados, request=context.get("request"))
        for modulo in modulos
        if lugar in modulo.paineis
    ]
    return format_html_join("", "{}", ((parte,) for parte in partes))
