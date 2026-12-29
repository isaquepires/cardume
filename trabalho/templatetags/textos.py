from django import template

from trabalho import textos
from trabalho.forms import DICA_DO_TEXTO

register = template.Library()


@register.filter
def formatar(texto, mencoes=()):
    """{{ card.descricao|formatar }}: links and simple formatting (see trabalho/textos.py). In a comment,
    `formatar:evento.mencoes` also marks the people it names."""
    return textos.formatar(texto, mencoes)


@register.simple_tag
def dica_do_texto():
    """How to format a text, for under its box."""
    return DICA_DO_TEXTO
