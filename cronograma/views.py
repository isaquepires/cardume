from datetime import timedelta

from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from modulos.registro import ligado_no_fluxo
from organizacoes.acesso import com_organizacao
from trabalho import capas, consultas
from trabalho.models import Card, Fluxo, Tag

from . import grafico, servicos
from .forms import DatasForm


def _fluxo(membro, pk):
    fluxo = get_object_or_404(Fluxo.objects.visiveis_para(membro).com_favorito(membro), pk=pk)
    if not ligado_no_fluxo(fluxo, "cronograma"):
        raise Http404
    return fluxo


def _dia(texto):
    try:
        return parse_date(texto or "")
    except ValueError:
        return None


@com_organizacao(modulo="cronograma")
def fluxo(request, organizacao, membro, fluxo):
    """The flow as a Gantt chart, with the board's filters, a window of a few weeks and its navigation. Finished work that
    ended before the window, or never had a due date, is only counted: it piles up, and nobody plans it any more."""
    fluxo = _fluxo(membro, fluxo)
    vinculos, filtros, filtrando = consultas.filtrar(request, consultas.vinculos_visiveis(fluxo, membro))
    escala = request.GET.get("escala") if request.GET.get("escala") in grafico.ESCALAS else grafico.PADRAO
    hoje = timezone.localdate()
    de = grafico.segunda_de(_dia(request.GET.get("de")) or hoje - timedelta(weeks=1))
    antigos = consultas.FEITO & (Q(card__prazo__isnull=True) | Q(card__prazo__lt=de))
    chaves = list(vinculos.exclude(antigos).values_list("pk", flat=True))
    dados = grafico.montar(fluxo, capas.preparar(organizacao, consultas.carregar(chaves, membro), membro), de, escala, membro)

    def endereco(**mudancas):
        consulta = request.GET.copy()
        for chave, valor in mudancas.items():
            consulta[chave] = valor
        return "?" + consulta.urlencode()

    passo = timedelta(weeks=grafico.ESCALAS[escala])
    return render(
        request,
        "cronograma/fluxo.html",
        {
            "fluxo": fluxo,
            "grafico": dados,
            "antigos": vinculos.filter(antigos).count(),
            "filtros": filtros,
            "filtrando": filtrando,
            "tags": Tag.objects.filter(organizacao=organizacao),
            "anterior": endereco(de=(dados.de - passo).isoformat()),
            "seguinte": endereco(de=(dados.de + passo).isoformat()),
            "hoje": endereco(de=(hoje - timedelta(weeks=1)).isoformat()),
            "escalas": [
                (codigo, rotulo, endereco(escala=codigo), codigo == escala)
                for codigo, rotulo in (("mes", _("5 semanas")), ("trimestre", _("3 meses")), ("semestre", _("6 meses")))
            ],
            "pode_editar": membro.pode("cards.editar"),
            # the board's filter form keeps the window and the scale
            "manter": [(chave, request.GET[chave]) for chave in ("escala", "de") if request.GET.get(chave)],
            "voltar": request.get_full_path(),
        },
    )


@require_POST
@com_organizacao(modulo="cronograma", permissao="cards.editar")
def datas(request, organizacao, membro, numero):
    """Saves a card's start and due date from the Gantt view, and goes back to it."""
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    if not any(ligado_no_fluxo(vinculo.fluxo, "cronograma") for vinculo in card.vinculos.select_related("fluxo")):
        raise Http404
    voltar = request.POST.get("voltar", "")
    if not url_has_allowed_host_and_scheme(voltar, allowed_hosts={request.get_host()}):
        voltar = reverse("trabalho:card", args=[organizacao.slug, card.numero])
    form = DatasForm(request.POST)
    if not form.is_valid():
        for erros in form.errors.values():
            for erro in erros:
                messages.error(request, erro)
        return redirect(voltar)
    # the form already refuses a start after the due date, the one thing the service would refuse
    if servicos.mudar_datas(card, request.user, form.cleaned_data["inicio"], form.cleaned_data["prazo"]):
        messages.success(request, _("Datas do card #%(numero)s salvas.") % {"numero": card.numero})
    return redirect(voltar)


