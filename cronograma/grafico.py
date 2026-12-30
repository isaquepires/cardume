"""What the Gantt view draws: a window of whole weeks, and in it each card's bar from its start to its due date,
grouped by the column the card is in."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from django.utils import formats, timezone

from trabalho.models import Tarefa

from .models import Inicio

# how many weeks each scale shows; the shorter one marks each day, the longer ones each week
ESCALAS = {"mes": 5, "trimestre": 13, "semestre": 26}
PADRAO = "trimestre"


def segunda_de(dia):
    return dia - timedelta(days=dia.weekday())


@dataclass
class Linha:
    vinculo: object
    inicio: object  # the bar's first day
    fim: object  # the due date
    inicio_previsto: object  # the start someone set, None when the bar starts on the day the card entered the flow
    coluna_inicial: int = 0  # grid columns of the bar, counted from 1; 0 when it is outside the window
    coluna_final: int = 0
    antes: bool = False  # the bar starts before the window
    depois: bool = False  # and ends after it
    marcos: list = field(default_factory=list)  # (task, grid column) of the milestones inside the window

    @property
    def card(self):
        return self.vinculo.card

    @property
    def visivel(self):
        return bool(self.coluna_inicial)


@dataclass
class Grupo:
    coluna: object
    linhas: list = field(default_factory=list)


@dataclass
class Grafico:
    de: object
    ate: object
    dias: int
    escala: str
    hoje: object
    coluna_de_hoje: int  # 0 when today is outside the window
    meses: list  # (label, first grid column, number of days)
    marcas: list  # (label, grid column, whether it is a weekend), each day or each week
    grupos: list
    sem_prazo: list


def _marcos(membro, vinculos, de, ate):
    """The milestones of these cards the member sees, due in the window, by card."""
    por_card = defaultdict(list)
    if membro.organizacao.recursos["marcos"]:
        do_periodo = Tarefa.objects.visiveis_para(membro).filter(
            card__in=[vinculo.card_id for vinculo in vinculos], marco=True, prazo__range=(de, ate)
        )
        for tarefa in do_periodo:
            por_card[tarefa.card_id].append((tarefa, (tarefa.prazo - de).days + 1))
    return por_card


def montar(fluxo, vinculos, de, escala, membro):
    """`vinculos` are the flow's links already filtered and painted (capas.preparar) for the member."""
    hoje = timezone.localdate()
    semanas = ESCALAS[escala]
    de = segunda_de(de)
    dias = semanas * 7
    ate = de + timedelta(days=dias - 1)
    inicios = dict(
        Inicio.objects.filter(card_id__in=[vinculo.card_id for vinculo in vinculos]).values_list("card_id", "data")
    )
    marcos = _marcos(membro, vinculos, de, ate)
    grupos = {coluna.pk: Grupo(coluna) for coluna in fluxo.colunas.all()}
    sem_prazo = []
    for vinculo in vinculos:
        previsto = inicios.get(vinculo.card_id)
        fim = vinculo.card.prazo
        if fim is None:
            vinculo.inicio_previsto = previsto
            sem_prazo.append(vinculo)
            continue
        inicio = min(previsto or timezone.localdate(vinculo.entrou_no_fluxo_em), fim)
        linha = Linha(vinculo, inicio, fim, previsto, antes=inicio < de, depois=fim > ate)
        if inicio <= ate and fim >= de:
            linha.coluna_inicial = (max(inicio, de) - de).days + 1
            linha.coluna_final = (min(fim, ate) - de).days + 2
            linha.marcos = marcos[vinculo.card_id]
        grupos[vinculo.coluna_id].linhas.append(linha)
    for grupo in grupos.values():
        grupo.linhas.sort(key=lambda linha: (linha.inicio, linha.fim, linha.card.numero))

    meses = []
    dia = de
    while dia <= ate:
        proximo = (dia.replace(day=1) + timedelta(days=32)).replace(day=1)
        fim_do_mes = min(proximo - timedelta(days=1), ate)
        meses.append((formats.date_format(dia, "F Y" if dia.year != hoje.year else "F"), (dia - de).days + 1, (fim_do_mes - dia).days + 1))
        dia = proximo
    if escala == "mes":
        marcas = [(str((de + timedelta(days=n)).day), n + 1, n % 7 >= 5) for n in range(dias)]
    else:
        marcas = [(str((de + timedelta(weeks=n)).day), n * 7 + 1, False) for n in range(semanas)]
    return Grafico(
        de=de,
        ate=ate,
        dias=dias,
        escala=escala,
        hoje=hoje,
        coluna_de_hoje=(hoje - de).days + 1 if de <= hoje <= ate else 0,
        meses=meses,
        marcas=marcas,
        grupos=[grupo for grupo in grupos.values() if grupo.linhas],
        sem_prazo=sem_prazo,
    )
