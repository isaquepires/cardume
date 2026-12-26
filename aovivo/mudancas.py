"""Notes when each flow and each card last changed, so an open page can ask, in one cheap query, whether it is stale.

It listens to the saving of what those pages show, not to the domain signals: reordering a column, a private task or
a change in the flow's columns send none, and the pages show them all."""

from django.db import transaction
from django.db.models import Q
from django.db.models.signals import post_delete, post_save
from django.utils import timezone

from modulos.registro import ligado
from trabalho import sinais
from trabalho.models import Card, Coluna, Evento, Fluxo, GrupoDeTarefas, Tarefa, Vinculo

from .models import CardMudou, FluxoMudou

# What the current transaction has changed waits in the connection itself, where the transaction lives. One that is
# rolled back may leave something behind, noted with the next commit: a page then looks again for nothing, no harm done
PENDENTES = "_aovivo_pendentes"
NADA = (frozenset(), frozenset())

# where each model says which card and which flow it belongs to. A link's own card is left out: its page does not show
# the order in a column, and whatever else changes in a link also writes a line in the card's timeline
ORIGENS = {
    Card: ("pk", None),
    Evento: ("card_id", None),
    Tarefa: ("card_id", None),
    GrupoDeTarefas: ("card_id", None),
    Vinculo: (None, "fluxo_id"),
    Coluna: (None, "fluxo_id"),
    Fluxo: (None, "pk"),
}


def ligar():
    for modelo in ORIGENS:
        post_save.connect(_salvou, sender=modelo, dispatch_uid=f"aovivo.salvou.{modelo.__name__}")
        post_delete.connect(_salvou, sender=modelo, dispatch_uid=f"aovivo.apagou.{modelo.__name__}")
    sinais.cards_em_lote.connect(_em_lote, dispatch_uid="aovivo.em_lote")


def _salvou(sender, instance, **_extra):
    do_card, do_fluxo = ORIGENS[sender]
    anotar(cards=[getattr(instance, do_card)] if do_card else (), fluxos=[getattr(instance, do_fluxo)] if do_fluxo else ())


def _em_lote(sender, fluxos, **_extra):
    anotar(fluxos=fluxos)


def anotar(cards=(), fluxos=()):
    """Notes the change once the transaction commits; many in the same transaction are written together."""
    cards, fluxos = {pk for pk in cards if pk}, {pk for pk in fluxos if pk}
    if not cards and not fluxos:
        return
    conexao = transaction.get_connection()
    antes_cards, antes_fluxos = getattr(conexao, PENDENTES, NADA)
    setattr(conexao, PENDENTES, (antes_cards | cards, antes_fluxos | fluxos))
    # a failure here is logged and never reaches the person, whose change is already saved
    transaction.on_commit(_gravar, robust=True)


def _gravar():
    conexao = transaction.get_connection()
    cards, fluxos = getattr(conexao, PENDENTES, NADA)
    if not cards and not fluxos:
        return
    setattr(conexao, PENDENTES, NADA)
    # what was deleted meanwhile is not in these queries, and has no page to refresh
    dos_cards = [card for card in Card.objects.filter(pk__in=cards).select_related("organizacao__plano") if ligado(card.organizacao, "aovivo")]
    do_que_mudou = Q(pk__in=fluxos) | Q(vinculos__card__in=[card.pk for card in dos_cards])
    dos_fluxos = [
        fluxo
        for fluxo in Fluxo.objects.filter(do_que_mudou).select_related("organizacao__plano").distinct()
        if ligado(fluxo.organizacao, "aovivo")
    ]
    agora = timezone.now()
    # always in the same order, so two changes at once do not wait for each other
    CardMudou.objects.bulk_create(
        [CardMudou(card=card, em=agora) for card in sorted(dos_cards, key=lambda card: card.pk)],
        update_conflicts=True, unique_fields=["card"], update_fields=["em"],
    )
    FluxoMudou.objects.bulk_create(
        [FluxoMudou(fluxo=fluxo, em=agora) for fluxo in sorted(dos_fluxos, key=lambda fluxo: fluxo.pk)],
        update_conflicts=True, unique_fields=["fluxo"], update_fields=["em"],
    )
