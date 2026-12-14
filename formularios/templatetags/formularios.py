from django import template

from ..models import Formulario

register = template.Library()


@register.simple_tag
def formularios_do_fluxo(fluxo):
    return list(Formulario.objects.filter(coluna__fluxo=fluxo).select_related("coluna"))
