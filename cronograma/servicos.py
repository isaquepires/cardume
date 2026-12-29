"""Changing a card's dates in the Gantt view: its planned start, kept here, and its due date, through the core."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from trabalho import servicos as trabalho

from .models import Inicio

# the module's word on the card's timeline, which shows it in each reader's language
INICIO = gettext_noop("início previsto")


@transaction.atomic
def mudar_datas(card, autor, inicio, prazo):
    """Sets the card's planned start (None takes it away) and its due date; returns whether anything changed."""
    if inicio and prazo and inicio > prazo:
        raise ValidationError(_("O início precisa ser antes do prazo ou no mesmo dia."), code="invertido")
    mudou = bool(trabalho.editar_card(card, autor, prazo=prazo))
    atual = Inicio.objects.filter(card=card).first()
    if (atual.data if atual else None) != inicio:
        if inicio is None:
            atual.delete()
        else:
            Inicio.objects.update_or_create(card=card, defaults={"data": inicio})
        trabalho.registrar_edicao(card, autor, [INICIO])
        mudou = True
    return mudou


def copiar_card(card, copia, membro, *, prazos=False):
    """The planned start goes to the card's copy together with the due date."""
    inicio = Inicio.objects.filter(card=card).first() if prazos else None
    if inicio is not None:
        Inicio.objects.create(card=copia, data=inicio.data)
