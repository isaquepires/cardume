"""Creating, changing and deleting events, and the member's secret calendar address."""

from django.db import transaction
from django.db.models import Q
from django.utils.translation import gettext_noop

from trabalho import servicos as trabalho

from .models import Assinatura, Compromisso, nova_chave

# the timeline keeps the interface's own word, and shows it in each reader's language
AGENDA = gettext_noop("Agenda")


def pode_editar(membro, compromisso):
    """Whoever created the event changes it (with "agenda.criar"); others, with "agenda.gerenciar"."""
    if membro.pode("agenda.gerenciar"):
        return True
    return compromisso.criado_por_id == membro.usuario_id and membro.pode("agenda.criar")


@transaction.atomic
def salvar(compromisso, participantes, por):
    """Saves a new or changed event and its participants; the cards it left or joined say so on their timelines."""
    card_antes = None
    if compromisso.pk is not None:
        card_antes = Compromisso.objects.filter(pk=compromisso.pk).values_list("card_id", flat=True).first()
    else:
        compromisso.criado_por = por
    compromisso.save()
    compromisso.participantes.set(participantes)
    cards = {card_id for card_id in (card_antes, compromisso.card_id) if card_id is not None}
    for card in compromisso.organizacao.cards.filter(pk__in=cards):
        trabalho.registrar_edicao(card, por, [AGENDA])
    return compromisso


@transaction.atomic
def apagar(compromisso, por):
    card = compromisso.card
    compromisso.delete()
    if card is not None:
        trabalho.registrar_edicao(card, por, [AGENDA])


def meus(compromissos, usuario):
    """Among these events, the ones the person created or takes part in."""
    participa = Compromisso.participantes.through.objects.filter(usuario_id=usuario.pk).values("compromisso_id")
    return compromissos.filter(Q(criado_por_id=usuario.pk) | Q(pk__in=participa))


def assinatura(membro):
    return Assinatura.objects.get_or_create(membro=membro)[0]


def trocar_chave(membro):
    """A new secret address: the old one stops working at once."""
    atual = assinatura(membro)
    atual.chave = nova_chave()
    atual.save(update_fields=["chave"])
    return atual


def dados_pessoais(usuario, organizacoes):
    """The events the person created or takes part in."""
    compromissos = meus(Compromisso.objects.filter(organizacao_id__in=organizacoes), usuario).select_related("organizacao", "card")
    return [
        {
            "organizacao": compromisso.organizacao.slug,
            "titulo": compromisso.titulo,
            "inicio": compromisso.inicio.isoformat(),
            "fim": compromisso.fim.isoformat(),
            "local": compromisso.local,
            "card": compromisso.card.numero if compromisso.card else None,
            "criou": compromisso.criado_por_id == usuario.pk,
        }
        for compromisso in compromissos
    ]
