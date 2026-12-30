from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _

from organizacoes.acesso import com_organizacao
from trabalho.models import Card, Fluxo

from . import motor, resumo, servicos
from .forms import AutomacaoForm, HorarioForm
from .horario import da_organizacao
from .models import Automacao, Execucao

PERMISSAO = "automacoes.configurar"


def _fluxo_visivel(membro, pk):
    return get_object_or_404(Fluxo.objects.visiveis_para(membro), pk=pk)


@com_organizacao(modulo="automacoes", permissao=PERMISSAO)
def fluxo(request, organizacao, membro, fluxo):
    """The flow's automations, column by column, and its latest runs on the cards the member can see."""
    fluxo = _fluxo_visivel(membro, fluxo)
    nomes = resumo.Nomes(organizacao)
    regras = list(Automacao.objects.filter(coluna__fluxo=fluxo).select_related("coluna"))
    for regra in regras:
        regra.coluna.fluxo = fluxo  # the same one for all, so what the modules read of it is read once
    colunas = [
        (
            coluna,
            [
                {
                    "regra": regra,
                    "quando": resumo.quando(regra),
                    "condicoes": resumo.condicoes(regra, nomes),
                    "acoes": resumo.acoes(regra, nomes),
                }
                for regra in regras
                if regra.coluna_id == coluna.pk
            ],
        )
        for coluna in fluxo.colunas.order_by("ordem", "pk")
    ]
    execucoes = (
        Execucao.objects.filter(automacao__coluna__fluxo=fluxo, card__in=Card.objects.visiveis_para(membro))
        .select_related("automacao", "card")[:30]
    )
    return render(
        request,
        "automacoes/fluxo.html",
        {
            "fluxo": fluxo,
            "colunas": colunas,
            "tem_regras": bool(regras),
            "execucoes": [(execucao, motor.textos(execucao)) for execucao in execucoes],
        },
    )


@com_organizacao(modulo="automacoes", permissao=PERMISSAO)
def automacao(request, organizacao, membro, fluxo=None, pk=None):
    """Creates (with the flow in the URL) or changes and deletes (with the rule's pk) an automation."""
    regra = None
    if pk is not None:
        regra = get_object_or_404(Automacao.objects.visiveis_para(membro).select_related("coluna__fluxo"), pk=pk)
        fluxo = regra.coluna.fluxo
    else:
        fluxo = _fluxo_visivel(membro, fluxo)
    voltar = redirect("automacoes:fluxo", slug=organizacao.slug, fluxo=fluxo.pk)

    if request.method == "POST" and regra is not None and request.POST.get("acao") == "apagar":
        servicos.apagar_automacao(regra, por=request.user)
        messages.success(request, _("Automação %(nome)s apagada.") % {"nome": regra.nome})
        return voltar

    inicial = AutomacaoForm.inicial(regra) if regra else {"coluna": request.GET.get("coluna")}
    form = AutomacaoForm(request.POST or None, initial=inicial, fluxo=fluxo, membro=membro, regra=regra)
    if request.method == "POST" and form.is_valid():
        if regra is None:
            regra = servicos.criar_automacao(organizacao, form.campos_da_regra(), por=request.user)
        else:
            servicos.alterar_automacao(regra, form.campos_da_regra(), por=request.user)
        messages.success(request, _("Automação %(nome)s salva.") % {"nome": regra.nome})
        return voltar
    return render(
        request,
        "automacoes/automacao.html",
        {"fluxo": fluxo, "regra": regra, "form": form, "horario": resumo.horario(da_organizacao(organizacao))},
    )


@com_organizacao(modulo="automacoes", admin=True)
def horario(request, organizacao, membro):
    """The organization's working hours, for the automations that wait only while people are at work."""
    atual = da_organizacao(organizacao)
    form = HorarioForm(request.POST or None, initial={"dias": atual.dias, "inicio": atual.inicio, "fim": atual.fim})
    if request.method == "POST" and form.is_valid():
        servicos.mudar_horario(organizacao, form.cleaned_data, por=request.user)
        messages.success(request, _("Horário de trabalho salvo."))
        return redirect("automacoes:horario", slug=organizacao.slug)
    return render(request, "automacoes/horario.html", {"form": form, "fuso": timezone.get_current_timezone_name()})
