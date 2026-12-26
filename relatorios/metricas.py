"""A flow's metrics, rebuilt from the timeline's move lines (linked, moved, unlinked), which keep the flow, the columns
and the moment. Nothing is stored for the reports: they are computed when someone asks, over the cards that person
may see."""

import math
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from statistics import median

from django.db.models import Count
from django.utils import timezone

from trabalho.models import Card, Coluna, Evento

TIPOS = (Evento.Tipo.VINCULADO, Evento.Tipo.MOVIDO, Evento.Tipo.DESVINCULADO)
# up to this many days, throughput is counted by week; beyond, by month
DIAS_POR_SEMANA = 92


@dataclass
class Estadia:
    """A time a card spent in one column; `fim` is None while it is still there."""

    coluna_id: int | None
    inicio: datetime
    fim: datetime | None = None

    def duracao(self, agora):
        return (self.fim or agora) - self.inicio


@dataclass
class Passagem:
    """One stay of a card in the flow, from entering it until leaving it (`saiu`), with the first time it reached a
    done column (`terminou`). `entrou` is None when the timeline does not show the card entering the flow.

    A card that entered straight into a done column (recorded already finished) counts as finished, but has no lead
    time: its work did not go through the flow. One that came that way from another tool does not count: it was
    finished there, not on the day someone imported it."""

    card_id: int
    entrou: datetime | None
    saiu: datetime | None = None
    terminou: datetime | None = None
    estadias: list = field(default_factory=list)

    @property
    def lead_time(self):
        if not (self.terminou and self.entrou) or self.terminou == self.entrou:
            return None
        return self.terminou - self.entrou


def passagens(fluxo, cards, ate):
    """The stays in the flow of the given cards (a queryset), up to the moment `ate`, in the order of the cards."""
    finalizadas = set(fluxo.colunas.filter(tipo=Coluna.Tipo.FINALIZADO).values_list("pk", flat=True))
    eventos = (
        Evento.objects.filter(fluxo=fluxo, tipo__in=TIPOS, quando__lt=ate, card__in=cards)
        .order_by("card_id", "quando", "pk")
        .values_list("card_id", "tipo", "para_coluna_id", "quando", "dados__importado")
    )
    resultado, atual = [], None
    for card_id, tipo, para, quando, importado in eventos.iterator():
        nova = atual is None or atual.card_id != card_id or atual.saiu is not None
        if nova and tipo == Evento.Tipo.DESVINCULADO:
            continue  # leaving a stay whose start the timeline does not show
        if not nova and tipo == Evento.Tipo.VINCULADO:
            _sair(atual, quando)  # linked again with no line for leaving: the earlier stay ends here
            nova = True
        if nova:
            atual = Passagem(card_id, entrou=quando if tipo == Evento.Tipo.VINCULADO else None)
            resultado.append(atual)
        if tipo == Evento.Tipo.DESVINCULADO:
            _sair(atual, quando)
            continue
        if atual.estadias and atual.estadias[-1].fim is None:
            atual.estadias[-1].fim = quando
        atual.estadias.append(Estadia(para, quando))
        if para in finalizadas and atual.terminou is None and not importado:
            atual.terminou = quando
    return resultado


def _sair(passagem, quando):
    if passagem.estadias and passagem.estadias[-1].fim is None:
        passagem.estadias[-1].fim = quando
    passagem.saiu = quando


def percentil(valores, fracao):
    """The value below which `fracao` of the values fall (nearest rank), or None without values."""
    if not valores:
        return None
    ordenados = sorted(valores)
    return ordenados[max(0, math.ceil(fracao * len(ordenados)) - 1)]


def mediana(valores):
    return median(valores) if valores else None


def intervalos(de, ate):
    """The throughput's periods between the dates `de` and `ate` (both included): weeks starting on Monday up to
    DIAS_POR_SEMANA days, months beyond. Each is (first day, last day, by week), cut to the range."""
    semanal = (ate - de).days < DIAS_POR_SEMANA
    resultado = []
    inicio = de - timedelta(days=de.weekday()) if semanal else de.replace(day=1)
    while inicio <= ate:
        if semanal:
            seguinte = inicio + timedelta(days=7)
        else:
            seguinte = date(inicio.year + inicio.month // 12, inicio.month % 12 + 1, 1)
        resultado.append((max(inicio, de), min(seguinte - timedelta(days=1), ate), semanal))
        inicio = seguinte
    return resultado


def inicio_do_dia(dia):
    return timezone.make_aware(datetime.combine(dia, time.min))


@dataclass
class Relatorio:
    fluxo: object
    de: date
    ate: date
    colunas: list
    passagens: list
    terminadas: list
    vazao: list
    lead_times: list
    por_coluna: list
    wip: list
    cards: dict
    agora: datetime

    @property
    def lead_time_mediano(self):
        return mediana(self.lead_times)

    @property
    def lead_time_85(self):
        return percentil(self.lead_times, 0.85)

    @property
    def em_andamento(self):
        return sum(item["total"] for item in self.wip)


def calcular(fluxo, membro, de, ate):
    """The flow's report between the dates `de` and `ate` (both included), over the cards the member may see."""
    inicio, fim = inicio_do_dia(de), inicio_do_dia(ate + timedelta(days=1))
    agora = min(timezone.now(), fim)
    cards = Card.objects.visiveis_para(membro)
    colunas = list(fluxo.colunas.order_by("ordem", "pk"))
    todas = passagens(fluxo, cards, fim)
    terminadas = [passagem for passagem in todas if passagem.terminou and inicio <= passagem.terminou < fim]
    lead_times = [passagem.lead_time for passagem in terminadas if passagem.lead_time is not None]

    vazao = []
    for primeiro, ultimo, semanal in intervalos(de, ate):
        comeco, final = inicio_do_dia(primeiro), inicio_do_dia(ultimo + timedelta(days=1))
        total = sum(1 for passagem in terminadas if comeco <= passagem.terminou < final)
        vazao.append({"de": primeiro, "ate": ultimo, "semanal": semanal, "total": total})

    # the time in each column, over the stays that ended in the period
    tempos = {coluna.pk: [] for coluna in colunas}
    for passagem in todas:
        for estadia in passagem.estadias:
            if estadia.fim and inicio <= estadia.fim < fim and estadia.coluna_id in tempos:
                tempos[estadia.coluna_id].append(estadia.fim - estadia.inicio)
    por_coluna = [
        {
            "coluna": coluna,
            "mediana": mediana(tempos[coluna.pk]),
            "estadias": len(tempos[coluna.pk]),
            "previsto": timedelta(hours=coluna.tempo_estimado_horas) if coluna.tempo_estimado_horas else None,
        }
        for coluna in colunas
        if coluna.tipo != Coluna.Tipo.FINALIZADO
    ]

    # work in progress now, in the columns that are not done
    agora_por_coluna = dict(
        fluxo.vinculos.filter(card__in=cards).values("coluna").annotate(total=Count("pk")).values_list("coluna", "total")
    )
    wip = [
        {"coluna": coluna, "total": agora_por_coluna.get(coluna.pk, 0), "limite": coluna.limite_wip}
        for coluna in colunas
        if coluna.tipo != Coluna.Tipo.FINALIZADO
    ]

    ids = {passagem.card_id for passagem in todas} | set(fluxo.vinculos.filter(card__in=cards).values_list("card_id", flat=True))
    cartoes = (
        Card.objects.filter(pk__in=ids).select_related("lider").prefetch_related("equipe", "tags").in_bulk()
    )
    return Relatorio(
        fluxo, de, ate, colunas, todas, terminadas, vazao, lead_times, por_coluna, wip, cartoes, agora
    )


def comparacoes(relatorio):
    """Cards finished in the period and their median lead time, and the cards in progress now, by lead, by team
    member and by tag (the cards' current ones). Each list is sorted by cards finished, then in progress."""
    abertos = set(
        relatorio.fluxo.vinculos.filter(card_id__in=relatorio.cards, coluna__tipo__in=[Coluna.Tipo.ENTRADA, Coluna.Tipo.ANDAMENTO])
        .values_list("card_id", flat=True)
    )
    grupos = {"lider": {}, "equipe": {}, "tag": {}}

    def chaves(card):
        yield "lider", card.lider
        for pessoa in card.equipe.all():
            yield "equipe", pessoa
        for tag in card.tags.all():
            yield "tag", tag

    def grupo(dimensao, chave):
        return grupos[dimensao].setdefault(chave, {"chave": chave, "terminados": 0, "leads": [], "abertos": 0})

    for passagem in relatorio.terminadas:
        for dimensao, chave in chaves(relatorio.cards[passagem.card_id]):
            item = grupo(dimensao, chave)
            item["terminados"] += 1
            if passagem.lead_time is not None:
                item["leads"].append(passagem.lead_time)
    for card_id in abertos:
        for dimensao, chave in chaves(relatorio.cards[card_id]):
            grupo(dimensao, chave)["abertos"] += 1
    resultado = {}
    for dimensao, itens in grupos.items():
        lista = [{**item, "mediana": mediana(item["leads"])} for item in itens.values()]
        lista.sort(key=lambda item: (-item["terminados"], -item["abertos"], str(item["chave"] or "")))
        resultado[dimensao] = lista
    return resultado
