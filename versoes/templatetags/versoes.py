from django import template

from ..models import Versao

register = template.Library()


@register.simple_tag
def total_de_versoes(card):
    return Versao.objects.filter(card=card).count()
