"""What the pages show: a person's week (the timesheet), a card's hours and the team's hours over a period.

Hours always add up in full, so totals match whoever looks. What a viewer may not see is the card itself: entries
on cards they do not see come together under one line with no title."""

from dataclasses import dataclass, field
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum
from django.utils import timezone

from trabalho.models import Card, Evento

from .models import Previsao, Registro


def segunda_de(dia):
    """The Monday of the day's week."""
    return dia - timedelta(days=dia.weekday())


def _visiveis(membro, ids):
    return set(Card.objects.visiveis_para(membro).filter(pk__in=ids).values_list("pk", flat=True))


@dataclass
class LinhaDaSemana:
    card: Card | None  # None: the cards the viewer does not see
    por_dia: list = field(default_factory=lambda: [0] * 7)

    @property
    def total(self):
        return sum(self.por_dia)


@dataclass
class Semana:
    dias: list
    linhas: list
    registros: list

    @property
    def por_dia(self):
        return [sum(linha.por_dia[indice] for linha in self.linhas) for indice in range(7)]

    @property
    def totais(self):
        """(day, minutes) for the week's totals row."""
        return list(zip(self.dias, self.por_dia, strict=True))

    @property
    def total(self):
        return sum(linha.total for linha in self.linhas)


def semana(membro, pessoa_id, segunda):
    """The person's entries in the week from this Monday, by card and day, for this viewer."""
    dias = [segunda + timedelta(days=indice) for indice in range(7)]
    registros = list(
        Registro.objects.filter(organizacao_id=membro.organizacao_id, pessoa_id=pessoa_id, dia__range=(dias[0], dias[-1]))
        .select_related("card", "corrigido_por")
        .order_by("dia", "criado_em", "pk")
    )
    visiveis = _visiveis(membro, {registro.card_id for registro in registros})
    linhas = {}
    for registro in registros:
        registro.card_visivel = registro.card_id in visiveis
        chave = registro.card_id if registro.card_visivel else None
        linha = linhas.setdefault(chave, LinhaDaSemana(registro.card if registro.card_visivel else None))
        linha.por_dia[(registro.dia - segunda).days] += registro.minutos
    ordenadas = sorted(linhas.values(), key=lambda linha: (linha.card is None, linha.card.numero if linha.card else 0))
    for linha in ordenadas:
        linha.celulas = list(zip(dias, linha.por_dia, strict=True))
    return Semana(dias, ordenadas, registros)


@dataclass
class HorasDoCard:
    total: int
    por_pessoa: list  # (user or None, minutes), most first
    previstas: int | None
    registros: list
    quantidade: int

    @property
    def acima_do_previsto(self):
        return self.previstas is not None and self.total > self.previstas

    @property
    def percentual(self):
        """How much of the planned hours the recorded ones fill, for the meter (at most 100)."""
        if not self.previstas:
            return 0
        return min(100, round(self.total * 100 / self.previstas))


def do_card(card, membro, limite=None):
    """The card's hours. With "horas.ver" the member sees everyone's entries; otherwise only their own."""
    registros = Registro.objects.filter(card=card).select_related("pessoa", "corrigido_por")
    if not membro.pode("horas.ver"):
        registros = registros.filter(pessoa_id=membro.usuario_id)
    somas = registros.values("pessoa_id").annotate(minutos=Sum("minutos")).order_by("-minutos", "pessoa_id")
    pessoas = get_user_model().objects.in_bulk([soma["pessoa_id"] for soma in somas if soma["pessoa_id"]])
    previsao = Previsao.objects.filter(card=card).first()
    lista = list(registros[:limite] if limite else registros)
    return HorasDoCard(
        total=sum(soma["minutos"] for soma in somas),
        por_pessoa=[(pessoas.get(soma["pessoa_id"]), soma["minutos"]) for soma in somas],
        previstas=previsao.minutos if previsao else None,
        registros=lista,
        quantidade=registros.count() if limite else len(lista),
    )


def da_semana(membro):
    """The member's own hours today and this week, for the dashboard."""
    hoje = timezone.localdate()
    minhas = Registro.objects.filter(
        organizacao_id=membro.organizacao_id, pessoa_id=membro.usuario_id, dia__range=(segunda_de(hoje), hoje)
    )
    somas = minhas.aggregate(semana=Sum("minutos"), hoje=Sum("minutos", filter=Q(dia=hoje)))
    return somas["hoje"] or 0, somas["semana"] or 0


def registros_da_equipe(membro, de, ate, fluxo=None, pessoa_id=None):
    """The organization's entries between these days (inclusive), from the cards that were ever in the flow, of
    one person, when given."""
    registros = Registro.objects.filter(organizacao_id=membro.organizacao_id, dia__range=(de, ate))
    if fluxo is not None:
        passaram = Evento.objects.filter(fluxo=fluxo, tipo=Evento.Tipo.VINCULADO).values("card_id")
        registros = registros.filter(Q(card_id__in=passaram) | Q(card__vinculos__fluxo=fluxo)).distinct()
    if pessoa_id is not None:
        registros = registros.filter(pessoa_id=pessoa_id)
    return registros


@dataclass
class LinhaDoCard:
    card: Card | None
    minutos: int
    pessoas: int
    total: int | None = None  # all the card's hours, since the first entry
    previstas: int | None = None

    @property
    def acima_do_previsto(self):
        return self.previstas is not None and self.total is not None and self.total > self.previstas


@dataclass
class Equipe:
    por_card: list
    por_pessoa: list  # (user or None, minutes, cards)
    total: int


def equipe(membro, de, ate, fluxo=None, pessoa_id=None):
    """The team's hours in the period, by card and by person."""
    registros = registros_da_equipe(membro, de, ate, fluxo, pessoa_id)
    somas_por_card = list(
        Registro.objects.filter(pk__in=registros.values("pk"))
        .values("card_id")
        .annotate(minutos=Sum("minutos"), pessoas=Count("pessoa_id", distinct=True))
        .order_by("-minutos", "card_id")
    )
    ids = [soma["card_id"] for soma in somas_por_card]
    visiveis = _visiveis(membro, ids)
    cards = Card.objects.in_bulk(visiveis)
    totais = dict(
        Registro.objects.filter(card_id__in=visiveis).values("card_id").annotate(total=Sum("minutos")).values_list("card_id", "total")
    )
    previstas = dict(Previsao.objects.filter(card_id__in=visiveis).values_list("card_id", "minutos"))
    por_card, escondidas = [], LinhaDoCard(None, 0, 0)
    for soma in somas_por_card:
        if soma["card_id"] in visiveis:
            por_card.append(
                LinhaDoCard(
                    cards[soma["card_id"]], soma["minutos"], soma["pessoas"], totais.get(soma["card_id"]),
                    previstas.get(soma["card_id"]),
                )
            )
        else:
            escondidas.minutos += soma["minutos"]
    if escondidas.minutos:
        por_card.append(escondidas)

    somas_por_pessoa = list(
        Registro.objects.filter(pk__in=registros.values("pk"))
        .values("pessoa_id")
        .annotate(minutos=Sum("minutos"), cards=Count("card_id", distinct=True))
        .order_by("-minutos", "pessoa_id")
    )
    pessoas = get_user_model().objects.in_bulk([soma["pessoa_id"] for soma in somas_por_pessoa if soma["pessoa_id"]])
    por_pessoa = [(pessoas.get(soma["pessoa_id"]), soma["minutos"], soma["cards"]) for soma in somas_por_pessoa]
    return Equipe(por_card, por_pessoa, sum(linha.minutos for linha in por_card))
