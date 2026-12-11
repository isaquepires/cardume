from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from organizacoes.acesso import com_organizacao
from trabalho.models import Fluxo

from . import servicos
from .embutidos import EMBUTIDOS, POR_CHAVE
from .models import Modelo


def _modelo(organizacao, chave):
    """A template by its key: a built-in one's name, or "org-<id>" for one of the organization's."""
    if chave in POR_CHAVE:
        embutido = POR_CHAVE[chave]
        return str(embutido.nome), str(embutido.descricao), embutido.colunas_para_criar()
    if chave.startswith("org-") and chave[4:].isdigit():
        modelo = get_object_or_404(Modelo, organizacao=organizacao, pk=int(chave[4:]))
        return modelo.nome, modelo.descricao, modelo.colunas
    raise Http404


@com_organizacao(modulo="modelos", permissao="fluxos.criar")
def lista(request, organizacao, membro):
    """The templates to start a flow from: the organization's own, then the ones that come with Cardume."""
    proprios = [
        {"chave": f"org-{modelo.pk}", "modelo": modelo, "nome": modelo.nome, "descricao": modelo.descricao, "colunas": modelo.colunas}
        for modelo in Modelo.objects.filter(organizacao=organizacao)
    ]
    embutidos = [
        {"chave": embutido.chave, "nome": embutido.nome, "descricao": embutido.descricao, "colunas": embutido.colunas_para_criar()}
        for embutido in EMBUTIDOS
    ]
    return render(request, "modelos/lista.html", {"proprios": proprios, "embutidos": embutidos})


@require_POST
@com_organizacao(modulo="modelos", permissao="fluxos.criar")
def usar(request, organizacao, membro, chave):
    nome_do_modelo, descricao, colunas = _modelo(organizacao, chave)
    nome = request.POST.get("nome", "").strip() or nome_do_modelo
    try:
        fluxo = servicos.criar_fluxo(
            organizacao, nome[:120], colunas, descricao, request.user, privado=request.POST.get("privado") == "on"
        )
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
        return redirect("modelos:lista", slug=organizacao.slug)
    messages.success(request, _("Fluxo %(nome)s criado a partir do modelo.") % {"nome": fluxo.nome})
    return redirect("trabalho:quadro", slug=organizacao.slug, pk=fluxo.pk)


@require_POST
@com_organizacao(modulo="modelos", permissao="fluxos.configurar")
def salvar(request, organizacao, membro, fluxo):
    fluxo = get_object_or_404(Fluxo.objects.visiveis_para(membro), pk=fluxo)
    modelo = servicos.salvar_como_modelo(fluxo, request.POST.get("nome", ""), por=request.user)
    messages.success(request, _("O modelo %(nome)s foi salvo. Ele aparece ao criar um fluxo.") % {"nome": modelo.nome})
    return redirect("modelos:lista", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="modelos", permissao="fluxos.configurar")
def apagar(request, organizacao, membro, pk):
    modelo = get_object_or_404(Modelo, organizacao=organizacao, pk=pk)
    servicos.apagar_modelo(modelo, por=request.user)
    messages.success(request, _("Modelo %(nome)s apagado. Os fluxos criados com ele continuam.") % {"nome": modelo.nome})
    return redirect("modelos:lista", slug=organizacao.slug)
