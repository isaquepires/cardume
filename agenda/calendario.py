"""What goes on each day of the calendar: events, and the due dates of active cards and of open tasks."""

from calendar import Calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import time, timedelta

from django.db.models import Q
from django.urls import reverse
from django.utils import formats, timezone

from trabalho.models import Card, Tarefa

from . import servicos
from .forms import momento
from .models import Compromisso


@dataclass
class Item:
    tipo: str  # compromisso, card or tarefa
    titulo: str
    url: str
    hora: time | None = None
    atrasado: bool = False
    numero: int | None = None
    marco: bool = False  # a task that is a delivery milestone

    @property
    def ordem(self):
        tipos = {"compromisso": 0, "card": 1, "tarefa": 2}
        return (tipos[self.tipo], not self.marco, self.hora is not None, self.hora or time.min, self.titulo.lower())


def semanas(ano, mes):
    """The month's weeks, whole, starting on the language's first day of the week (Sunday in Brazil)."""
    primeiro = (formats.get_format("FIRST_DAY_OF_WEEK") - 1) % 7  # Django counts from Sunday, Python from Monday
    return Calendar(primeiro).monthdatescalendar(ano, mes)


def itens(membro, primeiro, ultimo, *, so_meus=False):
    """Everything the member sees from the first to the last day, both included, by day."""
    slug = membro.organizacao.slug
    usuario = membro.usuario
    por_dia = defaultdict(list)

    compromissos = Compromisso.objects.visiveis_para(membro).entre(momento(primeiro), momento(ultimo + timedelta(days=1)))
    if so_meus:
        compromissos = servicos.meus(compromissos, usuario)
    for compromisso in compromissos:
        comeca = timezone.localtime(compromisso.inicio)
        termina = timezone.localtime(compromisso.fim - timedelta(microseconds=1))
        dia = max(comeca.date(), primeiro)
        url = reverse("agenda:compromisso", args=[slug, compromisso.pk])
        while dia <= min(termina.date(), ultimo):
            hora = None if compromisso.dia_inteiro or dia != comeca.date() else comeca.time()
            por_dia[dia].append(Item("compromisso", compromisso.titulo, url, hora))
            dia += timedelta(days=1)

    hoje = timezone.localdate()
    cards = Card.objects.visiveis_para(membro).filter(status__in=Card.ABERTOS, prazo__range=(primeiro, ultimo))
    if so_meus:
        na_equipe = Card.equipe.through.objects.filter(usuario_id=usuario.pk).values("card_id")
        cards = cards.filter(Q(lider_id=usuario.pk) | Q(pk__in=na_equipe))
    for card in cards:
        url = reverse("trabalho:card", args=[slug, card.numero])
        por_dia[card.prazo].append(Item("card", card.titulo, url, atrasado=card.prazo < hoje, numero=card.numero))

    tarefas = Tarefa.objects.visiveis_para(membro).filter(concluida_em__isnull=True, prazo__range=(primeiro, ultimo))
    if so_meus:
        tarefas = tarefas.filter(responsavel_id=usuario.pk)
    com_marcos = membro.organizacao.recursos["marcos"]
    for tarefa in tarefas.select_related("card"):
        if tarefa.card is not None:
            url = reverse("trabalho:card", args=[slug, tarefa.card.numero])
        else:
            url = reverse("trabalho:tarefas", args=[slug])
        marco = tarefa.marco and com_marcos
        por_dia[tarefa.prazo].append(Item("tarefa", tarefa.titulo, url, tarefa.hora, atrasado=tarefa.atrasada, marco=marco))

    for lista in por_dia.values():
        lista.sort(key=lambda item: item.ordem)
    return por_dia
