from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from organizacoes.acesso import com_organizacao
from trabalho.models import Card, Fluxo

from . import servicos
from .forms import CampoForm, OpcoesFormSet, ValoresForm
from .models import Campo, Valor


def _fluxo_visivel(membro, pk):
    return get_object_or_404(Fluxo.objects.visiveis_para(membro), pk=pk)


@com_organizacao(modulo="campos", permissao="fluxos.configurar")
def fluxo(request, organizacao, membro, fluxo):
    """The flow's custom fields."""
    fluxo = _fluxo_visivel(membro, fluxo)
    campos = fluxo.campos.prefetch_related("opcoes")
    return render(request, "campos/fluxo.html", {"fluxo": fluxo, "campos": campos})


@com_organizacao(modulo="campos", permissao="fluxos.configurar")
def campo(request, organizacao, membro, fluxo=None, pk=None):
    """Creates (with the flow in the URL) or changes and deletes (with the field's pk) a custom field."""
    campo = None
    if pk is not None:
        campo = get_object_or_404(Campo.objects.visiveis_para(membro).select_related("fluxo"), pk=pk)
        fluxo = campo.fluxo
    else:
        fluxo = _fluxo_visivel(membro, fluxo)
    voltar = redirect("campos:fluxo", slug=organizacao.slug, fluxo=fluxo.pk)

    if request.method == "POST" and campo is not None and request.POST.get("acao") == "apagar":
        servicos.apagar_campo(campo, por=request.user)
        messages.success(request, _("Campo %(nome)s apagado.") % {"nome": campo.nome})
        return voltar

    dados = request.POST if request.method == "POST" else None
    form = CampoForm(dados, instance=campo, fluxo=fluxo)
    opcoes = OpcoesFormSet(dados, instance=campo or Campo(), prefix="opcoes")
    if dados is not None and form.is_valid():
        opcoes.exigir = form.cleaned_data["tipo"] in Campo.COM_OPCOES
        if not opcoes.exigir or opcoes.is_valid():
            campo = servicos.salvar_campo(form, opcoes, por=request.user)
            messages.success(request, _("Campo %(nome)s salvo.") % {"nome": campo.nome})
            return voltar
    return render(request, "campos/campo.html", {"fluxo": fluxo, "campo": campo, "form": form, "opcoes": opcoes})


@require_POST
@com_organizacao(modulo="campos", permissao="cards.editar")
def valores(request, organizacao, membro, numero, fluxo):
    """Saves a card's values for the custom fields of one of its flows."""
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    fluxo = get_object_or_404(
        Fluxo.objects.visiveis_para(membro).filter(vinculos__card=card).exclude(modulos_desligados__contains=["campos"]),
        pk=fluxo,
    )
    campos = list(fluxo.campos.all())
    atuais = {valor.campo_id: valor for valor in Valor.objects.filter(card=card, campo__in=campos)}
    form = ValoresForm(request.POST, campos=campos, valores=atuais, organizacao=organizacao, prefix=f"fluxo{fluxo.pk}")
    if form.is_valid():
        if servicos.salvar_valores(card, form.valores(), request.user):
            messages.success(request, _("Campos salvos."))
    else:
        erros = [f"{form.fields[nome].label}: {' '.join(lista)}" for nome, lista in form.errors.items()]
        messages.error(request, _("Não deu para salvar os campos. %(erros)s") % {"erros": " ".join(erros)})
    return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)
