from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from organizacoes.acesso import com_organizacao

from . import calculo, servicos
from .forms import IndicadorForm, PainelForm
from .models import MAXIMO_DE_INDICADORES, Indicador, Painel

acesso = com_organizacao(modulo="indicadores", permissao="indicadores.ver")


def _paineis(membro):
    """The organization's shared dashboards, then the member's own."""
    return (
        Painel.objects.filter(organizacao_id=membro.organizacao_id)
        .filter(Q(dono__isnull=True) | Q(dono_id=membro.usuario_id))
        .order_by(F("dono_id").asc(nulls_first=True), "nome", "pk")
    )


def _pode_editar(painel, membro):
    if painel.dono_id:
        return painel.dono_id == membro.usuario_id
    return membro.pode("indicadores.gerenciar")


def _painel(membro, pk, *, editar=False):
    painel = get_object_or_404(_paineis(membro), pk=pk)
    if editar and not _pode_editar(painel, membro):
        raise PermissionDenied
    return painel


def _indicador(membro, pk):
    indicador = get_object_or_404(Indicador.objects.select_related("painel"), pk=pk, painel__in=_paineis(membro))
    if not _pode_editar(indicador.painel, membro):
        raise PermissionDenied
    return indicador


@acesso
def inicio(request, organizacao, membro):
    primeiro = _paineis(membro).first()
    if primeiro:
        return redirect("indicadores:painel", organizacao.slug, primeiro.pk)
    return render(request, "indicadores/novo.html", {"form": PainelForm(membro=membro, novo=True), "vazio": True})


@acesso
def painel(request, organizacao, membro, pk):
    painel = _painel(membro, pk)
    hoje = timezone.localdate()
    indicadores = painel.indicadores.select_related("fluxo", "tag")
    return render(
        request,
        "indicadores/painel.html",
        {
            "painel": painel,
            "paineis": _paineis(membro),
            "resultados": [calculo.calcular(indicador, membro, hoje) for indicador in indicadores],
            "pode_editar": _pode_editar(painel, membro),
            "hoje": hoje,
        },
    )


@acesso
def novo(request, organizacao, membro):
    form = PainelForm(request.POST or None, membro=membro, novo=True)
    if request.method == "POST" and form.is_valid():
        nome = form.cleaned_data["nome"]
        compartilhado = form.cleaned_data.get("compartilhado", False)
        fluxo = form.cleaned_data["sugerido"]
        if fluxo:
            painel = servicos.criar_sugerido(organizacao, nome, fluxo, request.user, compartilhado=compartilhado)
            messages.success(request, _("Painel criado com os indicadores sugeridos."))
            return redirect("indicadores:painel", organizacao.slug, painel.pk)
        painel = servicos.criar_painel(organizacao, nome, request.user, compartilhado=compartilhado)
        messages.success(request, _("Painel criado. Agora adicione os indicadores."))
        return redirect("indicadores:editar", organizacao.slug, painel.pk)
    return render(request, "indicadores/novo.html", {"form": form, "paineis": _paineis(membro)})


def _edicao(request, membro, painel, *, form=None, novo_indicador=None):
    return render(
        request,
        "indicadores/editar.html",
        {
            "painel": painel,
            "paineis": _paineis(membro),
            "form": form or PainelForm(membro=membro, initial={"nome": painel.nome, "compartilhado": painel.compartilhado}),
            "indicadores": painel.indicadores.select_related("fluxo", "tag"),
            "novo_indicador": novo_indicador or IndicadorForm(membro=membro),
            "cheio": painel.indicadores.count() >= MAXIMO_DE_INDICADORES,
        },
    )


@acesso
def editar(request, organizacao, membro, pk):
    painel = _painel(membro, pk, editar=True)
    if request.method != "POST":
        return _edicao(request, membro, painel)
    form = PainelForm(request.POST, membro=membro)
    if not form.is_valid():
        return _edicao(request, membro, painel, form=form)
    compartilhado = form.cleaned_data.get("compartilhado", painel.compartilhado)
    servicos.alterar_painel(painel, request.user, nome=form.cleaned_data["nome"], compartilhado=compartilhado)
    messages.success(request, _("Painel salvo."))
    return redirect("indicadores:painel", organizacao.slug, painel.pk)


@require_POST
@acesso
def apagar(request, organizacao, membro, pk):
    painel = _painel(membro, pk, editar=True)
    servicos.apagar_painel(painel, request.user)
    messages.success(request, _("Painel %(nome)s apagado.") % {"nome": painel.nome})
    return redirect("indicadores:inicio", organizacao.slug)


@require_POST
@acesso
def novo_indicador(request, organizacao, membro, pk):
    painel = _painel(membro, pk, editar=True)
    if painel.indicadores.count() >= MAXIMO_DE_INDICADORES:
        messages.error(request, _("Um painel tem no máximo %(n)s indicadores.") % {"n": MAXIMO_DE_INDICADORES})
        return redirect("indicadores:editar", organizacao.slug, painel.pk)
    form = IndicadorForm(request.POST, membro=membro)
    if not form.is_valid():
        return _edicao(request, membro, painel, novo_indicador=form)
    indicador = form.save(commit=False)
    indicador.painel = painel
    servicos.salvar_indicador(indicador, request.user)
    messages.success(request, _("Indicador %(titulo)s adicionado.") % {"titulo": indicador.titulo})
    return redirect("indicadores:editar", organizacao.slug, painel.pk)


@acesso
def indicador(request, organizacao, membro, pk):
    indicador = _indicador(membro, pk)
    form = IndicadorForm(request.POST or None, instance=indicador, membro=membro)
    if request.method == "POST" and form.is_valid():
        servicos.salvar_indicador(form.save(commit=False), request.user)
        messages.success(request, _("Indicador %(titulo)s salvo.") % {"titulo": indicador.titulo})
        return redirect("indicadores:editar", organizacao.slug, indicador.painel_id)
    return render(
        request, "indicadores/indicador.html", {"indicador": indicador, "painel": indicador.painel, "form": form}
    )


@require_POST
@acesso
def apagar_indicador(request, organizacao, membro, pk):
    indicador = _indicador(membro, pk)
    servicos.apagar_indicador(indicador, request.user)
    messages.success(request, _("Indicador %(titulo)s apagado.") % {"titulo": indicador.titulo})
    return redirect("indicadores:editar", organizacao.slug, indicador.painel_id)


@require_POST
@acesso
def mover_indicador(request, organizacao, membro, pk):
    indicador = _indicador(membro, pk)
    servicos.mover_indicador(indicador, request.user, para_cima=request.POST.get("para") == "cima")
    return redirect("indicadores:editar", organizacao.slug, indicador.painel_id)
