from django import template

from modelos.models import GrupoPronto

register = template.Library()


@register.simple_tag
def grupos_prontos(organizacao):
    return list(GrupoPronto.objects.filter(organizacao=organizacao).only("pk", "nome"))
