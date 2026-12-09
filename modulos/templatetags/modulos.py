from django import template
from django.template.loader import render_to_string
from django.utils.html import format_html_join

from modulos.registro import ligados

register = template.Library()


@register.simple_tag(takes_context=True)
def paineis(context, lugar):
    """Renders, in this place of the page, the panels of the modules turned on in the organization."""
    organizacao = context.get("organizacao")
    if organizacao is None:
        return ""
    dados = context.flatten()
    partes = [
        render_to_string(modulo.paineis[lugar], dados, request=context.get("request"))
        for modulo in ligados(organizacao)
        if lugar in modulo.paineis
    ]
    return format_html_join("", "{}", ((parte,) for parte in partes))
