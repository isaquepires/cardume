from django import template

from automacoes.models import Automacao

register = template.Library()


@register.simple_tag
def automacoes_ligadas(fluxo):
    return Automacao.objects.filter(coluna__fluxo=fluxo, ativa=True).count()
