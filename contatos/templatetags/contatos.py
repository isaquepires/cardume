from django import template

from ..models import Contato

register = template.Library()


@register.simple_tag
def contatos_do_card(card):
    return list(card.contatos.select_related("empresa"))


@register.simple_tag
def total_de_emails(card):
    return card.mensagens.count()


# with more contacts than this, the card's page looks them up instead of listing them all
MAXIMO_NA_LISTA = 100


@register.simple_tag
def contatos_para_ligar(organizacao, card):
    """The contacts the card may still get, for a list to choose from, or `muitos` when there are too many for it."""
    outros = Contato.objects.filter(organizacao=organizacao).exclude(cards=card).select_related("empresa")
    lista = list(outros[: MAXIMO_NA_LISTA + 1])
    muitos = len(lista) > MAXIMO_NA_LISTA
    return {"lista": [] if muitos else lista, "muitos": muitos}
