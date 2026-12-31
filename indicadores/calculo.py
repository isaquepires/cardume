"""Each indicator's numbers, computed when someone opens the dashboard, over the cards that person may see."""

from dataclasses import dataclass, field
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, F
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, ngettext

from relatorios import graficos, metricas
from trabalho import status as situacao
from trabalho.models import Card, Fluxo, Tag, Vinculo

from .models import Indicador

# bars in a grouped indicator before the rest join in "Others"
MAXIMO_DE_BARRAS = 8
# cards in a list
MAXIMO_NA_LISTA = 8
# week labels under a throughput chart, so they never touch in a narrower indicator
ROTULOS_POR_LARGURA = {Indicador.Largura.TERCO: 4, Indicador.Largura.METADE: 6, Indicador.Largura.INTEIRA: 14}


@dataclass
class Resultado:
    """What a dashboard shows for one indicator: `aviso` instead of numbers when it cannot be computed."""

    indicador: Indicador
    aviso: str = ""
    total: int = 0
    barras: list = field(default_factory=list)
    vazao: dict | None = None
    lead_time: object = None
    lead_time_85: object = None
    terminados: int = 0
    cards: list = field(default_factory=list)
    resto: int = 0
    descricao: str = ""


STATUS_NO_PLURAL = {
    situacao.EM_ABERTO: gettext_lazy("em aberto"),
    Card.Status.ATIVO: gettext_lazy("ativos"),
    Card.Status.AGUARDANDO: gettext_lazy("aguardando"),
    Card.Status.FINALIZADO: gettext_lazy("finalizados"),
    Card.Status.CANCELADO: gettext_lazy("cancelados"),
}
PRAZOS = {
    Indicador.Prazo.ATRASADOS: gettext_lazy("atrasados"),
    Indicador.Prazo.SEMANA: gettext_lazy("que vencem nos próximos 7 dias"),
    Indicador.Prazo.SEM: gettext_lazy("sem prazo"),
}


def descricao(indicador):
    """What the indicator counts, in a line: "In Production, active, with the tag Urgent"."""
    nome = indicador.fluxo.nome if indicador.fluxo_id else indicador.fluxo_nome
    if nome and indicador.agrupar_por != Indicador.Agrupar.FLUXO:
        partes = [_("em %(fluxo)s") % {"fluxo": nome}]
    else:
        partes = [_("em todos os fluxos")]
    if indicador.por_periodo:
        partes.append(
            ngettext(
                "terminados na última %(n)s semana", "terminados nas últimas %(n)s semanas", indicador.semanas
            ) % {"n": indicador.semanas}
        )
    else:
        if indicador.status:
            partes.append(str(STATUS_NO_PLURAL[indicador.status]))
        if indicador.prazo:
            partes.append(str(PRAZOS[indicador.prazo]))
    tag = indicador.tag.nome if indicador.tag_id else indicador.tag_nome
    if tag:
        partes.append(_("com a tag %(tag)s") % {"tag": tag})
    if indicador.lider == Indicador.Lider.EU:
        partes.append(_("liderados por você"))
    elif indicador.lider == Indicador.Lider.SEM:
        partes.append(_("sem líder"))
    texto = ", ".join(partes)
    return texto[:1].upper() + texto[1:]


def cards(indicador, membro, hoje=None):
    """The cards the member may see that pass the indicator's filters. The status and the due date do not apply to
    what is counted by period, which looks at the cards that finished."""
    hoje = hoje or timezone.localdate()
    resultado = Card.objects.visiveis_para(membro)
    # what is counted by period follows the flow's timeline, which keeps the cards that have since left it
    if indicador.fluxo_id and not indicador.por_periodo:
        resultado = resultado.filter(vinculos__fluxo_id=indicador.fluxo_id)
    if indicador.tag_id:
        resultado = resultado.filter(tags=indicador.tag_id)
    if indicador.lider == Indicador.Lider.EU:
        resultado = resultado.filter(lider=membro.usuario)
    elif indicador.lider == Indicador.Lider.SEM:
        resultado = resultado.filter(lider__isnull=True)
    if indicador.por_periodo:
        return resultado
    if indicador.status:
        resultado = resultado.filter(situacao.filtro(indicador.status))
    if indicador.prazo == Indicador.Prazo.ATRASADOS:
        # only open cards are late
        resultado = resultado.filter(prazo__lt=hoje, status__in=Card.ABERTOS)
    elif indicador.prazo == Indicador.Prazo.SEMANA:
        resultado = resultado.filter(prazo__range=(hoje, hoje + timedelta(days=7)))
    elif indicador.prazo == Indicador.Prazo.SEM:
        resultado = resultado.filter(prazo__isnull=True)
    return resultado


def _aviso(indicador, membro):
    if indicador.fluxo_id is None and indicador.fluxo_nome:
        return _("O fluxo %(nome)s foi apagado. Escolha outro fluxo para este indicador.") % {"nome": indicador.fluxo_nome}
    if indicador.tag_id is None and indicador.tag_nome:
        return _("A tag %(nome)s foi apagada. Escolha outra tag ou tire o filtro.") % {"nome": indicador.tag_nome}
    if indicador.pede_fluxo and indicador.fluxo_id is None:
        return _("Escolha um fluxo para este indicador.")
    if indicador.fluxo_id and not Fluxo.objects.visiveis_para(membro).filter(pk=indicador.fluxo_id).exists():
        return _("Este indicador é de um fluxo que você não vê.")
    return ""


def calcular(indicador, membro, hoje=None):
    resultado = _calcular(indicador, membro, hoje or timezone.localdate())
    resultado.descricao = descricao(indicador)
    return resultado


def _calcular(indicador, membro, hoje):
    aviso = _aviso(indicador, membro)
    if aviso:
        return Resultado(indicador, aviso=aviso)
    selecionados = cards(indicador, membro, hoje)
    tipo = indicador.tipo
    if tipo == Indicador.Tipo.NUMERO:
        return Resultado(indicador, total=selecionados.count())
    if tipo == Indicador.Tipo.AGRUPADO:
        return Resultado(indicador, barras=_barras(indicador, membro, selecionados), total=selecionados.count())
    if tipo == Indicador.Tipo.LISTA:
        ordenados = selecionados.select_related("lider").order_by(F("prazo").asc(nulls_last=True), "numero")
        lista = list(ordenados[: MAXIMO_NA_LISTA + 1])
        total = len(lista) if len(lista) <= MAXIMO_NA_LISTA else selecionados.count()
        return Resultado(indicador, cards=lista[:MAXIMO_NA_LISTA], total=total, resto=max(0, total - MAXIMO_NA_LISTA))
    return _por_periodo(indicador, selecionados, hoje)


def _por_periodo(indicador, selecionados, hoje):
    """Throughput by week, or the lead time, of the cards that finished in the indicator's last weeks."""
    segunda = hoje - timedelta(days=hoje.weekday())
    de = segunda - timedelta(weeks=indicador.semanas - 1)
    inicio, fim = metricas.inicio_do_dia(de), metricas.inicio_do_dia(hoje + timedelta(days=1))
    terminadas = [
        passagem
        for passagem in metricas.passagens(indicador.fluxo, selecionados, fim)
        if passagem.terminou and inicio <= passagem.terminou < fim
    ]
    if indicador.tipo == Indicador.Tipo.LEAD_TIME:
        lead_times = [passagem.lead_time for passagem in terminadas if passagem.lead_time is not None]
        return Resultado(
            indicador,
            terminados=len(terminadas),
            lead_time=metricas.mediana(lead_times),
            lead_time_85=metricas.percentil(lead_times, 0.85),
        )
    semanas = []
    for numero in range(indicador.semanas):
        primeiro = de + timedelta(weeks=numero)
        comeco, final = metricas.inicio_do_dia(primeiro), metricas.inicio_do_dia(primeiro + timedelta(days=7))
        total = sum(1 for passagem in terminadas if comeco <= passagem.terminou < final)
        semanas.append({"de": primeiro, "ate": min(primeiro + timedelta(days=6), hoje), "semanal": True, "total": total})
    rotulos = ROTULOS_POR_LARGURA[indicador.largura]
    return Resultado(indicador, vazao=graficos.vazao(semanas, rotulos), terminados=len(terminadas))


def _barras(indicador, membro, selecionados):
    """The grouped indicator's bars: (name, total), plus the column's WIP limit when grouped by column."""
    por = indicador.agrupar_por
    if por == Indicador.Agrupar.COLUNA:
        contagem = dict(
            Vinculo.objects.filter(fluxo_id=indicador.fluxo_id, card__in=selecionados)
            .values("coluna").annotate(total=Count("pk")).values_list("coluna", "total")
        )
        colunas = indicador.fluxo.colunas.order_by("ordem", "pk")
        linhas = [
            {"nome": coluna.nome, "total": contagem.get(coluna.pk, 0), "limite": coluna.limite_wip} for coluna in colunas
        ]
        return _escala(linhas)
    if por == Indicador.Agrupar.STATUS:
        contagem = dict(selecionados.values("status").annotate(total=Count("pk")).values_list("status", "total"))
        # a status the organization turned off still shows while there are cards with it
        em_uso = dict(situacao.para_dar(membro.organizacao))
        situacoes = [opcao for opcao in Card.Status.choices if opcao[0] in em_uso or contagem.get(opcao[0])]
        return _escala([{"nome": rotulo, "total": contagem.get(valor, 0)} for valor, rotulo in situacoes])
    if por == Indicador.Agrupar.LIDER:
        contagem = dict(selecionados.values("lider").annotate(total=Count("pk")).values_list("lider", "total"))
        pessoas = get_user_model().objects.in_bulk([pk for pk in contagem if pk])
        linhas = [
            {"nome": pessoas[pk].nome_de_exibicao if pk else _("Sem líder"), "total": total} for pk, total in contagem.items()
        ]
    elif por == Indicador.Agrupar.TAG:
        contagem = dict(selecionados.values("tags").annotate(total=Count("pk")).values_list("tags", "total"))
        nomes = dict(Tag.objects.filter(pk__in=[pk for pk in contagem if pk]).values_list("pk", "nome"))
        linhas = [{"nome": nomes[pk] if pk else _("Sem tag"), "total": total} for pk, total in contagem.items()]
    else:  # by flow, among the flows the member sees
        contagem = (
            Vinculo.objects.filter(card__in=selecionados, fluxo__in=Fluxo.objects.visiveis_para(membro))
            .values("fluxo__nome").annotate(total=Count("pk"))
        )
        linhas = [{"nome": item["fluxo__nome"], "total": item["total"]} for item in contagem]
    linhas.sort(key=lambda linha: (-linha["total"], str(linha["nome"]).lower()))
    if len(linhas) > MAXIMO_DE_BARRAS:
        resto = linhas[MAXIMO_DE_BARRAS - 1 :]
        linhas = linhas[: MAXIMO_DE_BARRAS - 1] + [{"nome": _("Outros"), "total": sum(linha["total"] for linha in resto)}]
    return _escala(linhas)


def _escala(linhas):
    maior = max((max(linha["total"], linha.get("limite") or 0) for linha in linhas), default=0)
    for linha in linhas:
        linha["largura"] = 100 * linha["total"] / maior if maior else 0
        limite = linha.get("limite")
        linha["referencia"] = 100 * limite / maior if limite and maior else None
        linha["acima"] = bool(limite) and linha["total"] > limite
    return linhas
