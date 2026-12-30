from django import template

from automacoes import resumo
from automacoes.horario import da_organizacao
from automacoes.models import Automacao

register = template.Library()


@register.simple_tag
def automacoes_ligadas(fluxo):
    return Automacao.objects.filter(coluna__fluxo=fluxo, ativa=True).count()


@register.simple_tag
def horario_de_trabalho(organizacao):
    return resumo.horario(da_organizacao(organizacao))
