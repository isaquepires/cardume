from django import template

from notificacoes import servicos

register = template.Library()


@register.simple_tag
def por_ler(membro):
    return servicos.nao_lidas(membro)
