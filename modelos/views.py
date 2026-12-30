from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from modulos import registro
from organizacoes.acesso import com_organizacao
from organizacoes.recursos import POR_CODIGO as POR_RECURSO
from trabalho.models import Card, Fluxo, GrupoDeTarefas

from . import grupos, servicos
from . import kits as kits_de_uso
from .embutidos import EMBUTIDOS, POR_CHAVE
from .forms import GrupoProntoForm, TarefasProntasFormSet
from .models import GrupoPronto, Modelo


def _titulos(organizacao, codigos):
    """The titles of these modules, each with whether it is on in the organization."""
    lista = []
    for codigo in codigos:
        modulo = registro.obter(codigo)
        if modulo is not None:
            lista.append((modulo.titulo, registro.ligado(organizacao, codigo)))
    return lista


def _modelo(organizacao, chave):
    """A template by its key: a built-in one's name, or "org-<id>" for one of the organization's. Returns its name,
    description, columns and modules' setup."""
    if chave in POR_CHAVE:
        embutido = POR_CHAVE[chave]
        return str(embutido.nome), str(embutido.descricao), embutido.colunas_para_criar(), embutido.modulos_para_criar()
    if chave.startswith("org-") and chave[4:].isdigit():
        modelo = get_object_or_404(Modelo, organizacao=organizacao, pk=int(chave[4:]))
        return modelo.nome, modelo.descricao, modelo.colunas, modelo.modulos
    raise Http404


@com_organizacao(modulo="modelos", permissao="fluxos.criar")
def lista(request, organizacao, membro):
    """The templates to start a flow from: the organization's own, then the ones that come with Cardume."""
    proprios = [
        {
            "chave": f"org-{modelo.pk}",
            "modelo": modelo,
            "nome": modelo.nome,
            "descricao": modelo.descricao,
            "colunas": modelo.colunas,
            "inclui": _titulos(organizacao, modelo.modulos),
        }
        for modelo in Modelo.objects.filter(organizacao=organizacao)
    ]
    embutidos = [
        {
            "chave": embutido.chave,
            "nome": embutido.nome,
            "descricao": embutido.descricao,
            "colunas": embutido.colunas_para_criar(),
            "inclui": _titulos(organizacao, embutido.modulos),
        }
        for embutido in EMBUTIDOS
    ]
    return render(request, "modelos/lista.html", {"proprios": proprios, "embutidos": embutidos})


@require_POST
@com_organizacao(modulo="modelos", permissao="fluxos.criar")
def usar(request, organizacao, membro, chave):
    nome_do_modelo, descricao, colunas, modulos = _modelo(organizacao, chave)
    nome = request.POST.get("nome", "").strip() or nome_do_modelo
    try:
        fluxo, deixados = servicos.criar_fluxo(
            organizacao,
            nome[:120],
            colunas,
            descricao,
            request.user,
            privado=request.POST.get("privado") == "on",
            modulos=modulos,
        )
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
        return redirect("modelos:lista", slug=organizacao.slug)
    messages.success(request, _("Fluxo %(nome)s criado a partir do modelo.") % {"nome": fluxo.nome})
    fora = [str(titulo) for titulo, _ligado in _titulos(organizacao, deixados)]
    if fora:
        messages.warning(
            request,
            _("Ficou de fora do modelo o que é de módulos desligados nesta organização: %(modulos)s.")
            % {"modulos": ", ".join(fora)},
        )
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


@com_organizacao(modulo="modelos", permissao="fluxos.configurar", recurso="grupos_de_tarefas")
def grupos_prontos(request, organizacao, membro):
    return render(request, "modelos/grupos.html", {"grupos": GrupoPronto.objects.filter(organizacao=organizacao)})


@com_organizacao(modulo="modelos", permissao="fluxos.configurar", recurso="grupos_de_tarefas")
def grupo_pronto(request, organizacao, membro, pk=None):
    """Creates (without a pk) or changes and deletes a ready-made group of tasks."""
    pronto = get_object_or_404(GrupoPronto, organizacao=organizacao, pk=pk) if pk is not None else None
    voltar = redirect("modelos:grupos", slug=organizacao.slug)
    if request.method == "POST" and pronto is not None and request.POST.get("acao") == "apagar":
        grupos.apagar(pronto, por=request.user)
        messages.success(request, _("Grupo pronto %(nome)s apagado. O que já está nos cards continua.") % {"nome": pronto.nome})
        return voltar
    form = GrupoProntoForm(request.POST or None, organizacao=organizacao, pronto=pronto)
    tarefas = TarefasProntasFormSet(
        request.POST or None, initial=pronto.tarefas if pronto else None, prefix="tarefas",
        form_kwargs={"com_marcos": organizacao.recursos["marcos"]},
    )
    if request.method == "POST" and form.is_valid() and tarefas.is_valid():
        salvo = grupos.salvar(organizacao, form.cleaned_data["nome"], tarefas.tarefas(), por=request.user, pronto=pronto)
        messages.success(request, _("Grupo pronto %(nome)s salvo.") % {"nome": salvo.nome})
        return voltar
    return render(request, "modelos/grupo.html", {"pronto": pronto, "form": form, "tarefas": tarefas})


@require_POST
@com_organizacao(modulo="modelos", permissao="fluxos.configurar", recurso="grupos_de_tarefas")
def guardar_grupo(request, organizacao, membro, grupo):
    """Keeps a card's group as a ready-made one, and opens it to be finished."""
    grupo = get_object_or_404(GrupoDeTarefas.objects.filter(card__in=Card.objects.visiveis_para(membro)), pk=grupo)
    try:
        pronto = grupos.guardar(grupo, por=request.user)
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
        return redirect("trabalho:card", slug=organizacao.slug, numero=grupo.card.numero)
    messages.success(request, _("Grupo pronto %(nome)s salvo. Se quiser, ajuste as tarefas abaixo.") % {"nome": pronto.nome})
    return redirect("modelos:grupo", slug=organizacao.slug, pk=pronto.pk)


@require_POST
@com_organizacao(modulo="modelos", permissao="tarefas.gerenciar", recurso="grupos_de_tarefas")
def usar_grupo(request, organizacao, membro, numero):
    """Puts a ready-made group of tasks on a card."""
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    escolhido = request.POST.get("grupo", "")
    pronto = get_object_or_404(GrupoPronto, organizacao=organizacao, pk=int(escolhido) if escolhido.isdecimal() else 0)
    grupos.usar(pronto, card, request.user)
    messages.success(request, _("Grupo %(nome)s colocado no card.") % {"nome": pronto.nome})
    return redirect(f"{reverse('trabalho:card', args=[organizacao.slug, card.numero])}#tarefas")


@com_organizacao(modulo="modelos", admin=True)
def kits(request, organizacao, membro):
    """The use kits, each with the modules it turns on, the flows it creates and the modules it could turn off."""
    do_plano = {modulo.codigo for modulo in registro.disponiveis(organizacao)}
    ligados = [modulo for modulo in registro.ligados(organizacao) if modulo.codigo != "modelos"]
    itens = []
    for kit in kits_de_uso.KITS:
        fluxos = [
            {"nome": nome, "colunas": POR_CHAVE[chave].colunas_para_criar(), "inclui": _titulos(organizacao, POR_CHAVE[chave].modulos)}
            for chave, nome in kit.fluxos
        ]
        itens.append(
            {
                "kit": kit,
                "liga": [registro.obter(codigo) for codigo in kit.modulos if registro.obter(codigo) is not None],
                "fora_do_plano": [registro.obter(codigo).titulo for codigo in kit.modulos if registro.obter(codigo) and codigo not in do_plano],
                "desligaria": [
                    *(modulo.titulo for modulo in ligados if modulo.codigo not in kit.modulos),
                    *(
                        POR_RECURSO[codigo].titulo
                        for codigo in kit.recursos_desligados
                        if organizacao.recursos.get(codigo)
                    ),
                ],
                "fluxos": fluxos,
                # its words in the language of whoever looks
                "vocabulario": kit.vocabulario.get((get_language() or "").lower(), {}),
            }
        )
    return render(request, "modelos/kits.html", {"itens": itens})


@require_POST
@com_organizacao(modulo="modelos", admin=True)
def aplicar(request, organizacao, membro, chave):
    kit = kits_de_uso.POR_CHAVE.get(chave)
    if kit is None:
        raise Http404
    fluxos, fora_do_plano = servicos.aplicar_kit(
        organizacao,
        kit,
        por=request.user,
        desligar_outros=request.POST.get("desligar_outros") == "on",
        usar_vocabulario=request.POST.get("usar_vocabulario") == "on",
    )
    messages.success(
        request,
        _("Kit %(kit)s aplicado. Fluxos criados: %(fluxos)s.")
        % {"kit": kit.nome, "fluxos": ", ".join(fluxo.nome for fluxo in fluxos)},
    )
    if fora_do_plano:
        messages.warning(
            request,
            _("Alguns módulos do kit não estão no plano da organização e ficaram de fora: %(modulos)s.")
            % {"modulos": ", ".join(str(registro.obter(codigo).titulo) for codigo in fora_do_plano if registro.obter(codigo))},
        )
    return redirect("trabalho:quadro", slug=organizacao.slug, pk=fluxos[0].pk)
