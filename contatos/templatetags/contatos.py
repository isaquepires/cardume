from django import template

from ..models import Contato

register = template.Library()


@register.simple_tag
def contatos_do_card(card):
    return list(card.contatos.select_related("empresa"))


@register.simple_tag
def total_de_emails(card):
    return card.mensagens.count()


@register.simple_tag
def contatos_para_ligar(organizacao, card):
    return Contato.objects.filter(organizacao=organizacao).exclude(cards=card).select_related("empresa")
