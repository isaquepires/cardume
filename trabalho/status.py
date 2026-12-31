"""A card's status, for whoever offers a choice of them: the ones the organization uses, and "open", which filters and
conditions take as one (an active card, or one waiting for somebody)."""

from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from .models import Card

EM_ABERTO = "aberto"
PARA_PROCURAR = [(EM_ABERTO, _("Em aberto")), *Card.Status.choices]


def para_dar(organizacao, atual=""):
    """The statuses someone may give a card, as (value, name). One the organization turned off is only there for the card
    that already has it (`atual`)."""
    return [opcao for opcao in Card.Status.choices if _em_uso(organizacao, opcao[0]) or opcao[0] == atual]


def para_procurar(organizacao, atual=""):
    """The statuses to filter by. Without the waiting status, "open" and "active" are the same, so only one is there."""
    if organizacao.recursos["aguardando"]:
        return PARA_PROCURAR
    a_mais = (Card.Status.ATIVO, Card.Status.AGUARDANDO)
    return [opcao for opcao in PARA_PROCURAR if opcao[0] not in a_mais or opcao[0] == atual]


def _em_uso(organizacao, status):
    return status != Card.Status.AGUARDANDO or organizacao.recursos["aguardando"]


def nome(valor):
    return dict(PARA_PROCURAR).get(valor, valor)


def filtro(valor, prefixo=""):
    """The query for cards with the status, or for any open one. `prefixo` is the path to the card ("card__")."""
    if valor == EM_ABERTO:
        return Q(**{f"{prefixo}status__in": Card.ABERTOS})
    return Q(**{f"{prefixo}status": valor})


def combina(card, valor):
    return card.aberto if valor == EM_ABERTO else card.status == valor
