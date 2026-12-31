from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q
from django.db.models.functions import Lower
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _l
from django.utils.translation import ngettext
from django.views.decorators.http import require_POST

from modulos import busca as buscador
from modulos.registro import buscar_nos_modulos, ligados, preparar_tarefas, resumos_das_colunas
from organizacoes.acesso import com_organizacao
from organizacoes.models import Membro

from . import busca as busca_do_nucleo
from . import capas, consultas, filtros, menu, planilhas, servicos
from . import status as situacao
from .busca import com_vinculos_visiveis
from .forms import (
    CardForm,
    ColunasFormSet,
    DuplicarCardForm,
    EditarTarefaForm,
    FluxoForm,
    NovoFluxoForm,
    TagForm,
    TarefaDoCardForm,
    TarefaForm,
    VirarCardForm,
    equipes_da_organizacao,
    pessoas_da_organizacao,
)
from .models import Card, Coluna, Evento, FiltroSalvo, Fluxo, GrupoDeTarefas, Tag, Tarefa, Vinculo, tarefas_vencidas

# how many cards each column of the board shows at first, how many more come in at a time, and the size of a list page
CARDS_POR_COLUNA = 50
MAIS_CARDS = 100
CARDS_POR_PAGINA = 100
TAREFAS_POR_PAGINA = 100
# how many results the search shows of each kind, and how many when the person asks for more of one of them
RESULTADOS_POR_GRUPO = 8
RESULTADOS_DO_GRUPO = 100
# how many tasks each list of the dashboard shows; the rest are in My tasks
TAREFAS_NO_PAINEL = 8


def _mensagem(erro):
    return " ".join(erro.messages) if isinstance(erro, ValidationError) else str(erro)


def _voltar(request, padrao):
    """Goes back to the page given in `voltar` (if it belongs to this site) or to the default address."""
    destino = request.POST.get("voltar") or request.GET.get("voltar")
    if destino and url_has_allowed_host_and_scheme(destino, {request.get_host()}, request.is_secure()):
        return redirect(destino)
    return redirect(padrao)


def _id(valor):
    """An id from a form; anything that is not a number becomes 0, which never exists (and gives a 404)."""
    return int(valor) if valor and valor.isdecimal() else 0


def _fluxo_visivel(membro, pk):
    return get_object_or_404(Fluxo.objects.visiveis_para(membro).com_favorito(membro), pk=pk)


def _card_visivel(membro, numero):
    return get_object_or_404(Card.objects.visiveis_para(membro).select_related("lider", "card_pai"), numero=numero)


def _vinculo_visivel(membro, pk):
    vinculo = get_object_or_404(
        Vinculo.objects.select_related("card", "fluxo", "coluna"),
        pk=pk,
        fluxo__in=Fluxo.objects.visiveis_para(membro),
        card__in=Card.objects.visiveis_para(membro),
    )
    return vinculo


def _tarefa_visivel(membro, pk):
    return get_object_or_404(Tarefa.objects.visiveis_para(membro).select_related("card", "responsavel"), pk=pk)


# Dashboard and lists


@com_organizacao()
def painel(request, organizacao, membro):
    eu = request.user
    hoje = timezone.localdate()
    abertas = Tarefa.objects.filter(organizacao=organizacao, responsavel=eu, concluida_em__isnull=True)
    partes = {
        "atrasadas": tarefas_vencidas(),
        "de_hoje": Q(prazo=hoje) & ~tarefas_vencidas(),
        "proximas": Q(prazo__gt=hoje) | Q(prazo=None),
    }
    totais = abertas.aggregate(**{parte: Count("pk", filter=filtro) for parte, filtro in partes.items()})
    listas = {
        parte: list(
            abertas.filter(filtro)
            .select_related("card")
            .order_by(F("prazo").asc(nulls_last=True), F("hora").asc(nulls_last=True), "-prioridade", "pk")[:TAREFAS_NO_PAINEL]
        )
        if totais[parte]
        else []
        for parte, filtro in partes.items()
    }
    preparar_tarefas(organizacao, [tarefa for lista in listas.values() for tarefa in lista])
    meus_cards = (
        Card.objects.visiveis_para(membro)
        .filter(Q(lider=eu) | Q(equipe=eu), status__in=Card.ABERTOS)
        .distinct()
        .prefetch_related(com_vinculos_visiveis(membro))
        .order_by("prazo", "-atualizado_em")[:12]
    )
    return render(
        request,
        "trabalho/painel.html",
        {
            "hoje": hoje,
            "atrasadas": listas["atrasadas"],
            "de_hoje": listas["de_hoje"],
            "proximas": listas["proximas"],
            "totais": totais,
            "a_mais": {parte: totais[parte] - len(lista) for parte, lista in listas.items()},
            "meus_cards": meus_cards,
            "sem_fluxos": not Fluxo.objects.visiveis_para(membro).filter(arquivado=False).exists(),
        },
    )


@com_organizacao()
def fluxos(request, organizacao, membro):
    todos = (
        Fluxo.objects.visiveis_para(membro)
        .com_favorito(membro)
        .annotate(total_de_cards=Count("vinculos"))
        .prefetch_related("colunas")
    )
    # by category, as in the side menu, but with the favorites in their own places
    ativos = menu.por_categoria([fluxo for fluxo in todos if not fluxo.arquivado])
    return render(request, "trabalho/fluxos.html", {"grupos": ativos, "arquivados": [f for f in todos if f.arquivado]})


@com_organizacao()
def busca(request, organizacao, membro):
    """The one search: what the core and each module find, in groups. `em` shows more of a single group."""
    texto = request.GET.get("q", "").strip()[: buscador.MAXIMO]
    if texto.startswith("#") and (numero := busca_do_nucleo.numero(texto)) is not None:
        # a card's number leads straight to it
        if Card.objects.visiveis_para(membro).filter(numero=numero).exists():
            return redirect("trabalho:card", slug=organizacao.slug, numero=numero)
    so_o_grupo, grupos = request.GET.get("em", ""), []
    if buscador.palavras(texto):
        limite = RESULTADOS_DO_GRUPO if so_o_grupo else RESULTADOS_POR_GRUPO
        grupos = [*busca_do_nucleo.buscar(membro, texto, limite), *buscar_nos_modulos(membro, texto, limite)]
        grupos = [grupo for grupo in grupos if grupo.achados and so_o_grupo in ("", grupo.codigo)]
    return render(
        request,
        "trabalho/busca.html",
        {"busca": texto, "grupos": grupos, "so_o_grupo": so_o_grupo, "total": sum(grupo.total for grupo in grupos)},
    )


@com_organizacao()
def cards(request, organizacao, membro):
    """All the cards the member sees, whatever their flow, with the same filters as the board and the flow as one more."""
    pedidos = filtros.ler(request.GET, de_todos=True)
    lista = filtros.aplicar(pedidos, Card.objects.visiveis_para(membro), membro)
    chaves = lista.order_by("-atualizado_em", "-pk").values_list("pk", flat=True)
    pagina = Paginator(chaves, 50).get_page(request.GET.get("pagina"))
    achados = (
        Card.objects.select_related("lider")
        .prefetch_related("tags", com_vinculos_visiveis(membro))
        .in_bulk(list(pagina.object_list))
    )
    return render(
        request,
        "trabalho/cards.html",
        {
            "pagina": pagina,
            "cards": [achados[chave] for chave in pagina.object_list],
            "consulta": filtros.consulta(pedidos, de_todos=True),
            **filtros.para_a_pagina(membro, pedidos),
        },
    )


@require_POST
@com_organizacao(recurso="filtros_salvos")
def salvar_filtro(request, organizacao, membro):
    """Keeps the filters in use with a name, for whoever is asking or, for those who may set flows up, for everybody."""
    fluxo = _fluxo_visivel(membro, _id(request.POST["fluxo"])) if request.POST.get("fluxo") else None
    compartilhado = request.POST.get("compartilhado") == "1"
    if compartilhado and not membro.pode("fluxos.configurar"):
        raise PermissionDenied
    try:
        filtro = filtros.salvar(membro, fluxo, request.POST.get("nome", ""), request.POST.get("consulta", ""), compartilhado)
    except ValidationError as erro:
        messages.error(request, _mensagem(erro))
    else:
        messages.success(request, _("Filtro %(nome)s salvo.") % {"nome": filtro.nome})
    return _voltar(request, _onde_filtra(organizacao, fluxo))


@require_POST
@com_organizacao(recurso="filtros_salvos")
def apagar_filtro(request, organizacao, membro, pk):
    filtro = get_object_or_404(FiltroSalvo.objects.filter(organizacao=organizacao).de(membro).select_related("fluxo"), pk=pk)
    if filtro.dono_id is None and not membro.pode("fluxos.configurar"):
        raise PermissionDenied
    if filtro.fluxo_id is not None:
        _fluxo_visivel(membro, filtro.fluxo_id)
    filtro.delete()
    messages.success(request, _("Filtro %(nome)s apagado.") % {"nome": filtro.nome})
    return _voltar(request, _onde_filtra(organizacao, filtro.fluxo))


def _onde_filtra(organizacao, fluxo):
    if fluxo is None:
        return reverse("trabalho:cards", args=[organizacao.slug])
    return reverse("trabalho:quadro", args=[organizacao.slug, fluxo.pk])


@com_organizacao()
def tarefas(request, organizacao, membro):
    form = TarefaForm(organizacao=organizacao, initial={"responsavel": request.user.pk})
    if request.method == "POST":
        form = TarefaForm(request.POST, organizacao=organizacao)
        if form.is_valid():
            dados = form.cleaned_data
            servicos.criar_tarefa(
                organizacao,
                dados["titulo"],
                request.user,
                responsavel=dados["responsavel"],
                prazo=dados["prazo"],
                hora=dados.get("hora"),
                prioridade=dados["prioridade"],
                descricao=dados["descricao"],
                tags=dados.get("tags", ()),
            )
            messages.success(request, _("Tarefa criada."))
            return redirect("trabalho:tarefas", slug=organizacao.slug)
    hoje = timezone.localdate()
    minhas = Tarefa.objects.filter(organizacao=organizacao, responsavel=request.user)
    # the tags on the person's open tasks, each a filter
    tags = Tag.objects.none()
    if organizacao.recursos["tags_em_tarefas"]:
        tags = Tag.objects.filter(tarefas__in=minhas.filter(concluida_em__isnull=True)).distinct()
    tag = Tag.objects.filter(organizacao=organizacao, pk=_id(request.GET.get("tag"))).first() if tags else None
    if tag is not None:
        minhas = minhas.filter(tags=tag)
    # the order of the tasks is the order of the groups, so a page never skips from one to another
    em_ordem = minhas.filter(concluida_em__isnull=True).order_by(*Tarefa._meta.ordering, "pk").select_related("card")
    pagina = Paginator(em_ordem, TAREFAS_POR_PAGINA).get_page(request.GET.get("pagina"))
    abertas = preparar_tarefas(organizacao, pagina)
    grupos = [
        (_("Atrasadas"), [t for t in abertas if t.venceu]),
        (_("Hoje"), [t for t in abertas if t.prazo == hoje and not t.venceu]),
        (_("Próximos dias"), [t for t in abertas if t.prazo and t.prazo > hoje]),
        (_("Sem prazo"), [t for t in abertas if not t.prazo]),
    ]
    concluidas = []
    if pagina.number == 1:
        concluidas = minhas.filter(concluida_em__gte=timezone.now() - timedelta(days=7)).select_related("card")
        concluidas = list(concluidas.order_by("-concluida_em")[: TAREFAS_POR_PAGINA + 1])
    return render(
        request,
        "trabalho/tarefas.html",
        {
            "form": form,
            "grupos": grupos,
            "nenhuma_aberta": not abertas,
            "pagina": pagina,
            "consulta": urlencode({"tag": tag.pk}) if tag else "",
            "tags": tags,
            "tag_escolhida": tag,
            **_lote_de_tarefas(request, organizacao),
            "concluidas": preparar_tarefas(organizacao, concluidas[:TAREFAS_POR_PAGINA]),
            "ha_mais_concluidas": len(concluidas) > TAREFAS_POR_PAGINA,
        },
    )


@com_organizacao()
def tags(request, organizacao, membro):
    form = TagForm()
    if request.method == "POST":
        if not membro.pode("tags.gerenciar"):
            raise PermissionDenied
        form = TagForm(request.POST)
        if form.is_valid():
            servicos.criar_tag(organizacao, form.cleaned_data["nome"], form.cleaned_data["cor"])
            messages.success(request, _("Tag criada."))
            return redirect("trabalho:tags", slug=organizacao.slug)
    lista = Tag.objects.filter(organizacao=organizacao).annotate(
        total_de_cards=Count("cards", distinct=True), total_de_tarefas=Count("tarefas", distinct=True)
    )
    return render(request, "trabalho/tags.html", {"form": form, "tags": lista})


@require_POST
@com_organizacao(permissao="tags.gerenciar")
def apagar_tag(request, organizacao, membro, pk):
    tag = get_object_or_404(Tag, pk=pk, organizacao=organizacao)
    servicos.apagar_tag(tag, por=request.user)
    messages.success(request, _("Tag %(nome)s apagada.") % {"nome": tag.nome})
    return redirect("trabalho:tags", slug=organizacao.slug)


# Flows and board


@com_organizacao(permissao="fluxos.criar")
def novo_fluxo(request, organizacao, membro):
    form = NovoFluxoForm(request.POST or None, membro=membro)
    if form.is_valid():
        dados = form.cleaned_data
        fluxo = servicos.criar_fluxo(
            organizacao,
            dados["nome"],
            request.user,
            colunas=dados["colunas"],
            descricao=dados["descricao"],
            categoria=dados["categoria"],
            privado=dados["privado"],
        )
        return redirect("trabalho:quadro", slug=organizacao.slug, pk=fluxo.pk)
    return render(request, "trabalho/novo_fluxo.html", {"form": form})


@com_organizacao()
def quadro(request, organizacao, membro, pk):
    """The flow's board. Each column shows its first cards or, when it is a done one, which only grows, the ones that
    got there last; the others come in with the link at its foot."""
    fluxo = _fluxo_visivel(membro, pk)
    vinculos, pedidos = filtros.filtrar(request, consultas.vinculos_visiveis(fluxo, membro), membro)

    todos = {}
    for chave, coluna_pk, entrou_em in vinculos.values_list("pk", "coluna_id", "entrou_na_coluna_em"):
        todos.setdefault(coluna_pk, []).append((chave, entrou_em))
    colunas = list(fluxo.colunas.select_related("responsavel"))
    na_tela = [chave for coluna in colunas for chave in _parte_da_coluna(request, coluna, todos.get(coluna.pk, []))]
    resumos = resumos_das_colunas(fluxo, vinculos)
    por_coluna = {}
    for vinculo in capas.preparar(organizacao, consultas.carregar(na_tela, membro), membro):
        por_coluna.setdefault(vinculo.coluna_id, []).append(vinculo)
    for coluna in colunas:
        coluna.lista = por_coluna.get(coluna.pk, [])
        coluna.resumo = resumos.get(coluna.pk, [])
    return render(
        request,
        "trabalho/quadro.html",
        {
            "fluxo": fluxo,
            "colunas": colunas,
            **filtros.para_a_pagina(membro, pedidos, fluxo),
            "tem_resumos": bool(resumos),
            "pode_arrastar": membro.pode("cards.editar"),
            "hoje": timezone.localdate(),
        },
    )


def _parte_da_coluna(request, coluna, todos):
    """The ids of the column's cards the board shows, of `todos`: (id, when it entered the column) pairs in order.
    Sets on the column what its lane needs to say about the others: `total`, `fora` (how many are left out),
    `endereco_mais` (the board with more of them) and `seguinte` (the first one left out, when they come after)."""
    pedido = request.GET.get(f"ate-{coluna.pk}", "")
    quantos = max(CARDS_POR_COLUNA, int(pedido)) if pedido.isdecimal() and len(pedido) < 7 else CARDS_POR_COLUNA
    coluna.total = len(todos)
    coluna.fora = max(0, coluna.total - quantos)
    coluna.seguinte = None
    if not coluna.fora:
        return [chave for chave, _entrou_em in todos]
    consulta = request.GET.copy()
    consulta[f"ate-{coluna.pk}"] = quantos + MAIS_CARDS
    coluna.endereco_mais = "?" + consulta.urlencode()
    if coluna.tipo == Coluna.Tipo.FINALIZADO:
        recentes = {chave for chave, _entrou_em in sorted(todos, key=lambda item: (item[1], item[0]))[-quantos:]}
        return [chave for chave, _entrou_em in todos if chave in recentes]
    coluna.seguinte = todos[quantos][0]
    return [chave for chave, _entrou_em in todos[:quantos]]


# the list's sortable columns: their label and the fields they sort by
ORDENS_DA_LISTA = {
    "numero": (_l("Número"), ["card__numero"]),
    "titulo": (_l("Título"), [Lower("card__titulo"), "card__numero"]),
    "coluna": (_l("Coluna"), ["coluna__ordem", "posicao", "id"]),
    "status": (_l("Status"), ["card__status", "card__numero"]),
    "lider": (_l("Líder"), [Lower("card__lider__nome"), "card__numero"]),
    "prazo": (_l("Prazo"), ["card__prazo", "card__numero"]),
}


def _ordenar(campos, decrescente):
    ordem = []
    for campo in campos:
        expressao = F(campo) if isinstance(campo, str) else campo
        ordem.append(expressao.desc(nulls_last=True) if decrescente else expressao.asc(nulls_last=True))
    return ordem


def _na_planilha(detalhe):
    return detalhe.texto if detalhe.planilha is None else detalhe.planilha


def _cards_da_lista(request, organizacao, membro, fluxo, por_pagina=None):
    """The flow's links with the board's filters, in the list's order, all of them or one page (`pagina`), painted, each
    with `extras`: the text of the modules' card face lines, one per label in `rotulos`, and `extras_na_planilha`: their
    values for a spreadsheet."""
    vinculos, pedidos = filtros.filtrar(request, consultas.vinculos_visiveis(fluxo, membro), membro)
    ordem = request.GET.get("ordem", "coluna")
    chave = ordem.removeprefix("-") if ordem.removeprefix("-") in ORDENS_DA_LISTA else "coluna"
    decrescente = ordem.startswith("-") and chave == ordem[1:]
    chaves = list(vinculos.order_by(*_ordenar(ORDENS_DA_LISTA[chave][1], decrescente)).values_list("pk", flat=True))
    pagina = Paginator(chaves, por_pagina).get_page(request.GET.get("pagina")) if por_pagina else None
    vinculos = capas.preparar(organizacao, consultas.carregar(pagina.object_list if pagina else chaves, membro), membro)
    rotulos = list(dict.fromkeys(detalhe.rotulo for vinculo in vinculos for detalhe in vinculo.detalhes))
    for vinculo in vinculos:
        por_rotulo = {detalhe.rotulo: detalhe for detalhe in vinculo.detalhes}
        vinculo.extras = [por_rotulo[rotulo].texto if rotulo in por_rotulo else "" for rotulo in rotulos]
        vinculo.extras_na_planilha = [
            _na_planilha(por_rotulo[rotulo]) if rotulo in por_rotulo else "" for rotulo in rotulos
        ]
    return vinculos, rotulos, pagina, pedidos, ordem, chave, decrescente


@com_organizacao(recurso="lista")
def lista(request, organizacao, membro, pk):
    """The flow's cards as a table, with the board's filters, sortable by column. The modules' card face lines
    (custom fields shown on the board...) become columns of their own."""
    fluxo = _fluxo_visivel(membro, pk)
    vinculos, rotulos, pagina, pedidos, ordem, chave, decrescente = _cards_da_lista(
        request, organizacao, membro, fluxo, por_pagina=CARDS_POR_PAGINA
    )
    consulta = request.GET.copy()
    consulta.pop("pagina", None)  # another order, or another page, starts from the same filters
    sem_pagina = consulta.urlencode()
    cabecalhos = []
    for nome, (rotulo, _campos) in ORDENS_DA_LISTA.items():
        consulta["ordem"] = f"-{nome}" if nome == chave and not decrescente else nome
        sentido = ("descending" if decrescente else "ascending") if nome == chave else ""
        cabecalhos.append({"chave": nome, "rotulo": rotulo, "url": "?" + consulta.urlencode(), "sentido": sentido})
    return render(
        request,
        "trabalho/lista.html",
        {
            "fluxo": fluxo,
            "vinculos": vinculos,
            "pagina": pagina,
            **filtros.para_a_pagina(membro, pedidos, fluxo, [("ordem", ordem)] if ordem != "coluna" else []),
            "consulta": sem_pagina,
            "cabecalhos": {cabecalho["chave"]: cabecalho for cabecalho in cabecalhos},
            "rotulos": rotulos,
            "colunas": fluxo.colunas.all(),
            "pessoas": pessoas_da_organizacao(organizacao),
            "status_opcoes": situacao.para_dar(organizacao),
        },
    )


@com_organizacao(recurso="lista")
def planilha_da_lista(request, organizacao, membro, pk, formato="csv"):
    """The cards of the flow's list, with its filters and order, for a spreadsheet: CSV or Excel."""
    fluxo = _fluxo_visivel(membro, pk)
    vinculos, rotulos, *_resto = _cards_da_lista(request, organizacao, membro, fluxo)
    tabela = planilhas.Planilha(
        nome=f"{fluxo.nome}-{timezone.localdate().isoformat()}",
        titulo=fluxo.nome,
        cabecalho=[
            _("Número"), _("Título"), _("Coluna"), _("Status"), _("Líder"), _("Equipe"), _("Tags"), _("Prazo"),
            _("Tarefas concluídas"), _("Tarefas"), _("Criado em"),
        ]
        + rotulos
        + [_("Sinais")],
    )
    for vinculo in vinculos:
        card = vinculo.card
        tabela.adicionar(
            [
                card.numero,
                card.titulo,
                vinculo.coluna.nome,
                card.get_status_display(),
                card.lider.nome_de_exibicao if card.lider else "",
                ", ".join(pessoa.nome_de_exibicao for pessoa in card.equipe.all()),
                ", ".join(tag.nome for tag in card.tags.all()),
                card.prazo,
                vinculo.tarefas_feitas,
                vinculo.total_de_tarefas,
                card.criado_em,
            ]
            + vinculo.extras_na_planilha
            + ["; ".join(sinal.texto for sinal in vinculo.sinais_de_cor)]
        )
    return planilhas.resposta(tabela, formato)


@require_POST
@com_organizacao(permissao="cards.editar", recurso="lista")
def lote(request, organizacao, membro, pk):
    """Moves, tags, sets the lead, the team or the status of the cards marked in the flow's list, through the same services as
    one card at a time, so each change reaches the timeline and the automations."""
    fluxo = _fluxo_visivel(membro, pk)
    voltar = _voltar(request, reverse("trabalho:lista", args=[organizacao.slug, fluxo.pk]))
    marcados = [_id(valor) for valor in request.POST.getlist("vinculos")]
    vinculos = list(
        Vinculo.objects.filter(fluxo=fluxo, pk__in=marcados, card__in=Card.objects.visiveis_para(membro))
        .select_related("card", "coluna")
        .prefetch_related("card__tags", "card__equipe")
    )
    if not vinculos:
        messages.error(request, _("Marque pelo menos um card."))
        return voltar
    acao = request.POST.get("acao")
    alterados = 0
    try:
        with transaction.atomic():
            if acao == "mover":
                coluna = get_object_or_404(Coluna, pk=_id(request.POST.get("coluna")), fluxo=fluxo)
                alterados = sum(1 for vinculo in vinculos if servicos.mover_card(vinculo, coluna, request.user))
            elif acao in ("por_tag", "tirar_tag"):
                tag = get_object_or_404(Tag, pk=_id(request.POST.get("tag")), organizacao=organizacao)
                for vinculo in vinculos:
                    tags = set(vinculo.card.tags.all())
                    novas = tags | {tag} if acao == "por_tag" else tags - {tag}
                    alterados += bool(servicos.editar_card(vinculo.card, request.user, tags=list(novas)))
            elif acao == "lider":
                lider = None
                if request.POST.get("lider"):
                    lider = get_object_or_404(pessoas_da_organizacao(organizacao), pk=_id(request.POST.get("lider")))
                alterados = sum(1 for vinculo in vinculos if servicos.editar_card(vinculo.card, request.user, lider=lider))
            elif acao == "por_equipe":
                entram = _pessoa_ou_equipe(organizacao, request.POST.get("quem", ""))
                for vinculo in vinculos:
                    da_equipe = {pessoa.pk: pessoa for pessoa in (*vinculo.card.equipe.all(), *entram)}
                    alterados += bool(servicos.editar_card(vinculo.card, request.user, equipe=list(da_equipe.values())))
            elif acao == "status" and request.POST.get("status") in Card.Status.values:
                status = request.POST["status"]
                alterados = sum(1 for vinculo in vinculos if servicos.alterar_status(vinculo.card, status, request.user))
            else:
                messages.error(request, _("Escolha o que fazer com os cards marcados."))
                return voltar
    except ValidationError as erro:
        messages.error(request, _mensagem(erro))
        return voltar
    messages.success(
        request, ngettext("%(total)s card alterado.", "%(total)s cards alterados.", alterados) % {"total": alterados}
    )
    return voltar


def _pessoa_ou_equipe(organizacao, valor):
    """The people a choice of the list's bulk actions stands for: one, or everyone on a team ("equipe-<id>")."""
    if valor.startswith(filtros.DA_EQUIPE):
        equipe = get_object_or_404(equipes_da_organizacao(organizacao), pk=_id(valor.removeprefix(filtros.DA_EQUIPE)))
        return list(equipe.pessoas.all())
    return [get_object_or_404(pessoas_da_organizacao(organizacao), pk=_id(valor))]


@require_POST
@com_organizacao()
def favoritar_fluxo(request, organizacao, membro, pk):
    """Puts the flow among the member's favorites in the side menu, or takes it out."""
    fluxo = _fluxo_visivel(membro, pk)
    servicos.favoritar_fluxo(fluxo, request.user)
    return _voltar(request, reverse("trabalho:quadro", args=[organizacao.slug, fluxo.pk]))


@com_organizacao(permissao="fluxos.configurar")
def configurar_fluxo(request, organizacao, membro, pk):
    fluxo = _fluxo_visivel(membro, pk)
    # the modules on in the organization that can be turned off in a single flow
    por_fluxo = [modulo for modulo in ligados(organizacao) if modulo.por_fluxo]
    if request.method == "POST" and request.POST.get("secao") == "modulos":
        marcados = set(request.POST.getlist("modulos"))
        desligados = [modulo.codigo for modulo in por_fluxo if modulo.codigo not in marcados]
        # modules off in the organization keep whatever this flow said about them
        outros = [codigo for codigo in fluxo.modulos_desligados or [] if codigo not in {m.codigo for m in por_fluxo}]
        servicos.escolher_modulos_do_fluxo(fluxo, desligados + outros, por=request.user)
        messages.success(request, _("Módulos do fluxo salvos."))
        return redirect("trabalho:configurar_fluxo", slug=organizacao.slug, pk=fluxo.pk)
    form = FluxoForm(request.POST or None, instance=fluxo, membro=membro, prefix="fluxo")
    pessoas = pessoas_da_organizacao(organizacao)
    colunas = ColunasFormSet(request.POST or None, instance=fluxo, prefix="colunas", form_kwargs={"pessoas": pessoas})
    if request.method == "POST" and form.is_valid() and colunas.is_valid():
        servicos.configurar_fluxo(form, colunas, por=request.user)
        messages.success(request, _("Fluxo salvo."))
        return redirect("trabalho:quadro", slug=organizacao.slug, pk=fluxo.pk)
    modulos = [(modulo, modulo.codigo not in (fluxo.modulos_desligados or [])) for modulo in por_fluxo]
    return render(
        request,
        "trabalho/configurar_fluxo.html",
        {"fluxo": fluxo, "form": form, "colunas": colunas, "modulos_do_fluxo": modulos},
    )


@require_POST
@com_organizacao(permissao="cards.criar")
def novo_card(request, organizacao, membro, pk, coluna_pk):
    """The field at the top of a lane: the new card goes to the top of it too, where the person can see it."""
    fluxo = _fluxo_visivel(membro, pk)
    coluna = get_object_or_404(Coluna, pk=coluna_pk, fluxo=fluxo)
    try:
        with transaction.atomic():
            card = servicos.criar_card(organizacao, request.POST.get("titulo", ""), request.user, coluna=coluna)
            primeiro = coluna.vinculos.exclude(card=card).order_by("posicao", "pk").first()
            if primeiro is not None:
                servicos.mover_card(card.vinculos.get(), coluna, request.user, antes_de=primeiro.pk)
    except ValidationError as erro:
        if request.htmx:
            return HttpResponse(_mensagem(erro), status=422)
        messages.error(request, _mensagem(erro))
        return redirect("trabalho:quadro", slug=organizacao.slug, pk=fluxo.pk)
    if request.htmx:
        [vinculo] = capas.preparar(organizacao, [consultas.vinculos_do_quadro(fluxo, membro).get(card=card)], membro)
        return render(request, "trabalho/_capa.html", {"vinculo": vinculo, "pode_arrastar": True})
    return redirect("trabalho:quadro", slug=organizacao.slug, pk=fluxo.pk)


@require_POST
@com_organizacao(permissao="cards.editar")
def mover(request, organizacao, membro, pk):
    """Moves a card to another column or position. The board calls it from JavaScript; the card page, from a form."""
    vinculo = _vinculo_visivel(membro, pk)
    coluna = get_object_or_404(Coluna, pk=_id(request.POST.get("coluna")), fluxo_id=vinculo.fluxo_id)
    try:
        mudou = servicos.mover_card(vinculo, coluna, request.user, antes_de=_id(request.POST.get("antes_de")))
    except ValidationError as erro:
        messages.error(request, _mensagem(erro))  # the board loads again and shows it
        if not request.POST.get("voltar"):
            return JsonResponse({"erro": _mensagem(erro)}, status=422)
    if request.POST.get("voltar"):
        return _voltar(request, reverse("trabalho:card", args=[organizacao.slug, vinculo.card.numero]))
    return JsonResponse({"mudou_de_coluna": mudou})


@require_POST
@com_organizacao(permissao="cards.editar")
def desvincular(request, organizacao, membro, pk):
    vinculo = _vinculo_visivel(membro, pk)
    servicos.desvincular_card(vinculo, request.user)
    messages.success(request, _("O card saiu do fluxo %(fluxo)s.") % {"fluxo": vinculo.fluxo})
    return redirect("trabalho:card", slug=organizacao.slug, numero=vinculo.card.numero)


# Card


@com_organizacao()
def card(request, organizacao, membro, numero):
    card = _card_visivel(membro, numero)
    fluxos_visiveis = Fluxo.objects.visiveis_para(membro)
    vinculos = (
        card.vinculos.filter(fluxo__in=fluxos_visiveis).select_related("fluxo", "coluna").prefetch_related("fluxo__colunas")
    )
    pode_duplicar = membro.pode("cards.criar") and membro.pode("cards.editar")
    # the ones with at least one column that takes cards by hand
    para_vincular = (
        fluxos_visiveis.filter(arquivado=False, pk__in=Coluna.objects.filter(sem_entrada_a_mao=False).values("fluxo"))
        .exclude(vinculos__card=card)
    )
    filhos = Card.objects.visiveis_para(membro).filter(card_pai=card).order_by("numero")
    # what happened in a private flow the person does not see would tell its name and its columns
    eventos = card.eventos.filter(Q(fluxo=None) | Q(fluxo__in=fluxos_visiveis)).select_related(
        "autor", "fluxo", "de_coluna", "para_coluna"
    )
    tarefas = preparar_tarefas(
        organizacao,
        Tarefa.objects.visiveis_para(membro)
        .filter(card=card)
        .select_related("responsavel")
        .order_by(F("concluida_em").asc(nulls_first=True), F("prazo").asc(nulls_last=True), F("hora").asc(nulls_last=True)),
    )
    # the tasks without a group first, then each group with its tasks and how many are done; with task groups
    # turned off, all of them together
    com_grupos = organizacao.recursos["grupos_de_tarefas"]
    grupos = [
        (grupo, [tarefa for tarefa in tarefas if tarefa.grupo_id == grupo.pk])
        for grupo in (card.grupos_de_tarefas.all() if com_grupos else [])
    ]
    return render(
        request,
        "trabalho/card.html",
        {
            "card": card,
            "vinculos": vinculos,
            "para_vincular": para_vincular,
            "filhos": filhos,
            "tarefas": tarefas,
            "marcos": [tarefa for tarefa in tarefas if tarefa.marco] if organizacao.recursos["marcos"] else [],
            "tarefas_sem_grupo": [tarefa for tarefa in tarefas if tarefa.grupo_id is None or not com_grupos],
            "grupos": [
                (grupo, lista, sum(1 for tarefa in lista if tarefa.concluida)) for grupo, lista in grupos
            ],
            "eventos": eventos[:200],
            "form": CardForm(organizacao=organizacao, card=card),
            "form_tarefa": TarefaDoCardForm(organizacao=organizacao, card=card, prefix="tarefa"),
            "form_duplicar": _form_de_duplicar(membro, card) if pode_duplicar else None,
            "pode_apagar": servicos.pode_apagar_card(membro, card),
            "status_opcoes": situacao.para_dar(organizacao, card.status),
            "hoje": timezone.localdate(),
            **(_lote_de_tarefas(request, organizacao) if tarefas and membro.pode("tarefas.gerenciar") else {}),
            # who can be called with an @ in a comment
            "nomes_para_mencionar": sorted(
                set(equipes_da_organizacao(organizacao).values_list("nome", flat=True))
                | {
                    outro.usuario.nome_de_exibicao
                    for outro in Membro.objects.filter(organizacao=organizacao, usuario__is_active=True)
                    .exclude(pk=membro.pk)
                    .select_related("usuario")
                },
                key=str.lower,
            ),
        },
    )


def _form_de_duplicar(membro, card, dados=None):
    fluxos = Fluxo.objects.visiveis_para(membro).filter(arquivado=False).prefetch_related("colunas")
    return DuplicarCardForm(dados, card=card, fluxos=fluxos, prefix="copia")


@require_POST
@com_organizacao(permissao="cards.criar")
def duplicar_card(request, organizacao, membro, numero):
    if not membro.pode("cards.editar"):
        raise PermissionDenied
    card = _card_visivel(membro, numero)
    form = _form_de_duplicar(membro, card, request.POST)
    if not form.is_valid():
        erros = [f"{form.fields[campo].label or campo}: {' '.join(lista)}" for campo, lista in form.errors.items()]
        messages.error(request, _("Não deu para duplicar. %(erros)s") % {"erros": " ".join(erros)})
        return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)
    dados = form.cleaned_data
    if dados["coluna"]:
        colunas = [Coluna.objects.select_related("fluxo").get(pk=dados["coluna"])]
    else:
        colunas = consultas.colunas_do_card(membro, card)
    with transaction.atomic():
        copias = [
            servicos.duplicar_card(
                card,
                membro,
                dados["titulo"],
                colunas=colunas,
                pessoas=dados["pessoas"],
                tarefas=dados["tarefas"],
                prazos=dados["prazos"],
            )
            for _copia in range(dados["copias"])
        ]
    if len(copias) == 1:
        messages.success(
            request,
            _("Card #%(numero)s criado, uma cópia do #%(original)s.") % {"numero": copias[0].numero, "original": card.numero},
        )
        return redirect("trabalho:card", slug=organizacao.slug, numero=copias[0].numero)
    numeros = ", ".join(f"#{copia.numero}" for copia in copias)
    messages.success(request, _("%(total)s cópias criadas: %(numeros)s.") % {"total": len(copias), "numeros": numeros})
    return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)


@com_organizacao()
def apagar_card(request, organizacao, membro, numero):
    """Asks before deleting a card, showing what goes with it, and deletes it."""
    card = _card_visivel(membro, numero)
    if not servicos.pode_apagar_card(membro, card):
        raise PermissionDenied
    if request.method == "POST":
        fluxo = card.vinculos.filter(fluxo__in=Fluxo.objects.visiveis_para(membro)).values_list("fluxo_id", flat=True).first()
        servicos.apagar_card(card, request.user)
        messages.success(request, _("Card #%(numero)s apagado.") % {"numero": numero})
        if fluxo is not None:
            return redirect("trabalho:quadro", slug=organizacao.slug, pk=fluxo)
        return redirect("trabalho:cards", slug=organizacao.slug)
    return render(
        request,
        "trabalho/apagar_card.html",
        {
            "card": card,
            "tarefas": Tarefa.objects.visiveis_para(membro).filter(card=card).count(),
            "comentarios": card.eventos.filter(tipo=Evento.Tipo.COMENTARIO).count(),
            "filhos": Card.objects.visiveis_para(membro).filter(card_pai=card).count(),
        },
    )


@require_POST
@com_organizacao(permissao="cards.editar")
def editar_card(request, organizacao, membro, numero):
    card = _card_visivel(membro, numero)
    form = CardForm(request.POST, organizacao=organizacao, card=card)
    if form.is_valid():
        servicos.editar_card(card, request.user, **form.cleaned_data)
        messages.success(request, _("Card salvo."))
    else:
        erros = [f"{form.fields[campo].label or campo}: {' '.join(lista)}" for campo, lista in form.errors.items()]
        messages.error(request, _("Não deu para salvar. %(erros)s") % {"erros": " ".join(erros)})
    return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)


@require_POST
@com_organizacao(permissao="cards.editar")
def alterar_status(request, organizacao, membro, numero):
    card = _card_visivel(membro, numero)
    try:
        servicos.alterar_status(card, request.POST.get("status", ""), request.user)
    except ValidationError as erro:
        messages.error(request, _mensagem(erro))
    return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)


@require_POST
@com_organizacao(permissao="cards.comentar")
def comentar(request, organizacao, membro, numero):
    card = _card_visivel(membro, numero)
    try:
        evento = servicos.comentar(card, request.user, request.POST.get("texto", ""))
    except ValidationError as erro:
        if request.htmx:
            return HttpResponse(_mensagem(erro), status=422)
        messages.error(request, _mensagem(erro))
        return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)
    if request.htmx:
        return _linha_do_comentario(request, evento)
    _dizer_quem_nao_ve(request, evento)
    return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)


def _linha_do_comentario(request, evento):
    nao_veem = [pessoa.nome_de_exibicao for pessoa in servicos.mencionados_que_nao_veem(evento)]
    contexto = {"evento": evento, "na_pagina_do_card": True, "nao_veem": nao_veem}
    return render(request, "trabalho/_evento.html", contexto)


def _dizer_quem_nao_ve(request, evento):
    """Whoever comments must know when a person they called will not come."""
    for pessoa in servicos.mencionados_que_nao_veem(evento):
        nome = pessoa.nome_de_exibicao
        messages.warning(request, _("%(nome)s não vê este card e não fica sabendo da menção.") % {"nome": nome})


@require_POST
@com_organizacao()
def comentario(request, organizacao, membro, pk):
    """Changes a comment, or deletes it."""
    evento = get_object_or_404(
        Evento.objects.select_related("card", "autor"),
        pk=pk,
        tipo=Evento.Tipo.COMENTARIO,
        card__in=Card.objects.visiveis_para(membro),
    )
    numero = evento.card.numero
    apagar = request.POST.get("acao") == "apagar"
    pode = servicos.pode_apagar_comentario if apagar else servicos.pode_editar_comentario
    if not pode(membro, evento):
        raise PermissionDenied
    try:
        if apagar:
            evento = servicos.apagar_comentario(evento, request.user)
        else:
            servicos.editar_comentario(evento, request.POST.get("texto", ""))
    except ValidationError as erro:
        if request.htmx:
            return HttpResponse(_mensagem(erro), status=422)
        messages.error(request, _mensagem(erro))
        return redirect("trabalho:card", slug=organizacao.slug, numero=numero)
    if request.htmx:
        return _linha_do_comentario(request, evento)
    _dizer_quem_nao_ve(request, evento)
    return redirect("trabalho:card", slug=organizacao.slug, numero=numero)


@require_POST
@com_organizacao(permissao="cards.editar", recurso="varios_fluxos")
def vincular(request, organizacao, membro, numero):
    card = _card_visivel(membro, numero)
    fluxo = _fluxo_visivel(membro, _id(request.POST.get("fluxo")))
    coluna = next(iter(consultas.colunas_a_mao(fluxo)), None)
    try:
        if not fluxo.colunas.exists():
            raise ValidationError(_("O fluxo %(fluxo)s não tem colunas.") % {"fluxo": fluxo})
        if coluna is None:
            raise ValidationError(_("Em nenhuma coluna de %(fluxo)s os cards entram à mão.") % {"fluxo": fluxo})
        servicos.vincular_card(card, coluna, request.user)
        messages.success(
            request, _("O card entrou no fluxo %(fluxo)s, na coluna %(coluna)s.") % {"fluxo": fluxo, "coluna": coluna.nome}
        )
    except ValidationError as erro:
        messages.error(request, _mensagem(erro))
    return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)


@require_POST
@com_organizacao(permissao="cards.criar", recurso="cards_filhos")
def novo_filho(request, organizacao, membro, numero):
    pai = _card_visivel(membro, numero)
    try:
        filho = servicos.criar_card(organizacao, request.POST.get("titulo", ""), request.user, card_pai=pai)
    except ValidationError as erro:
        messages.error(request, _mensagem(erro))
        return redirect("trabalho:card", slug=organizacao.slug, numero=pai.numero)
    messages.success(request, _("Card filho #%(numero)s criado.") % {"numero": filho.numero})
    return redirect("trabalho:card", slug=organizacao.slug, numero=pai.numero)


@require_POST
@com_organizacao(permissao="tarefas.gerenciar")
def nova_tarefa(request, organizacao, membro, numero):
    card = _card_visivel(membro, numero)
    form = TarefaDoCardForm(request.POST, organizacao=organizacao, card=card, prefix="tarefa")
    if form.is_valid():
        dados = form.cleaned_data
        servicos.criar_tarefa(
            organizacao,
            dados["titulo"],
            request.user,
            card=card,
            responsavel=dados["responsavel"],
            prazo=dados["prazo"],
            hora=dados.get("hora"),
            prioridade=dados["prioridade"],
            privada=dados["privada"] and organizacao.recursos["tarefas_privadas"],
            marco=dados["marco"] and organizacao.recursos["marcos"],
            grupo=dados["grupo"] if organizacao.recursos["grupos_de_tarefas"] else None,
        )
    else:
        so_a_hora = "titulo" not in form.errors and "prazo" in form.errors
        messages.error(request, form.errors["prazo"][0] if so_a_hora else _("Escreva o título da tarefa."))
    return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)


@require_POST
@com_organizacao(permissao="tarefas.gerenciar", recurso="grupos_de_tarefas")
def novo_grupo(request, organizacao, membro, numero):
    card = _card_visivel(membro, numero)
    try:
        servicos.criar_grupo_de_tarefas(card, request.POST.get("nome", ""))
    except ValidationError as erro:
        messages.error(request, _mensagem(erro))
    return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)


@require_POST
@com_organizacao(permissao="tarefas.gerenciar", recurso="grupos_de_tarefas")
def grupo(request, organizacao, membro, pk):
    """Renames or deletes a group of tasks."""
    grupo = get_object_or_404(GrupoDeTarefas.objects.filter(card__in=Card.objects.visiveis_para(membro)), pk=pk)
    if request.POST.get("acao") == "apagar":
        servicos.apagar_grupo_de_tarefas(grupo)
        messages.success(request, _("Grupo %(nome)s apagado. As tarefas dele ficaram no card.") % {"nome": grupo.nome})
    else:
        try:
            servicos.renomear_grupo_de_tarefas(grupo, request.POST.get("nome", ""))
        except ValidationError as erro:
            messages.error(request, _mensagem(erro))
    return redirect("trabalho:card", slug=organizacao.slug, numero=grupo.card.numero)


@com_organizacao()
def tarefa(request, organizacao, membro, pk):
    """A task's page: what it is about and, for whoever may, the form to change it and the button to delete it."""
    tarefa = _tarefa_visivel(membro, pk)
    if tarefa.card_id:
        padrao = reverse("trabalho:card", args=[organizacao.slug, tarefa.card.numero])
    else:
        padrao = reverse("trabalho:tarefas", args=[organizacao.slug])
    pode_editar = servicos.pode_editar_tarefa(membro, tarefa)
    form = None
    if request.method == "POST":
        if not pode_editar:
            raise PermissionDenied
        if request.POST.get("acao") == "apagar":
            servicos.apagar_tarefa(tarefa, request.user)
            messages.success(request, _("Tarefa %(titulo)s apagada.") % {"titulo": tarefa.titulo})
            return _voltar(request, padrao)
        form = EditarTarefaForm(request.POST, organizacao=organizacao, tarefa=tarefa)
        if form.is_valid():
            servicos.editar_tarefa(tarefa, request.user, **form.cleaned_data)
            messages.success(request, _("Tarefa salva."))
            return _voltar(request, padrao)
    elif pode_editar:
        form = EditarTarefaForm(organizacao=organizacao, tarefa=tarefa)
    [tarefa] = preparar_tarefas(organizacao, [tarefa])
    vira_card = organizacao.recursos["tarefa_vira_card"] and servicos.pode_transformar_em_card(membro, tarefa)
    return render(
        request,
        "trabalho/tarefa.html",
        {
            "tarefa": tarefa,
            "form": form,
            "form_virar_card": _form_de_virar_card(membro, tarefa) if vira_card else None,
            "destino": _voltar(request, padrao).url,
            "pode_concluir": servicos.pode_concluir_tarefa(membro, tarefa),
        },
    )


def _lote_de_tarefas(request, organizacao):
    """For the pages that list tasks: the addresses that turn the marking of several tasks on and off, and, while it is
    on (`?lote=1`), what the bar of bulk actions offers."""
    if not organizacao.recursos["tarefas_em_lote"]:
        return {}
    consulta = request.GET.copy()
    marcando = consulta.pop("lote", None) == ["1"]
    sem_lote = f"{request.path}?{consulta.urlencode()}" if consulta else request.path
    consulta["lote"] = "1"
    contexto = {"pode_marcar": True, "url_do_lote": f"?{consulta.urlencode()}#tarefas", "url_sem_lote": f"{sem_lote}#tarefas"}
    if marcando:
        contexto |= {
            "marcando": True,
            "pessoas_do_lote": pessoas_da_organizacao(organizacao),
            "prioridades": Tarefa.Prioridade.choices,
            "tags_do_lote": Tag.objects.filter(organizacao=organizacao) if organizacao.recursos["tags_em_tarefas"] else [],
        }
    return contexto


@require_POST
@com_organizacao(recurso="tarefas_em_lote")
def lote_de_tarefas(request, organizacao, membro):
    """Completes, reopens, deletes or changes one thing of the marked tasks, through the same services as one at a time.
    The ones the member may not change stay as they are, and the message counts them."""
    voltar = _voltar(request, reverse("trabalho:tarefas", args=[organizacao.slug]))
    marcadas = [_id(valor) for valor in request.POST.getlist("tarefas")]
    tarefas = list(
        Tarefa.objects.visiveis_para(membro).filter(pk__in=marcadas).select_related("card", "responsavel").prefetch_related("tags")
    )
    if not tarefas:
        messages.error(request, _("Marque pelo menos uma tarefa."))
        return voltar
    acao, autor = request.POST.get("acao"), request.user
    if acao in ("concluir", "reabrir"):
        mudar = {"concluir": servicos.concluir_tarefa, "reabrir": servicos.reabrir_tarefa}[acao]
        pode, fazer = servicos.pode_concluir_tarefa, lambda tarefa: mudar(tarefa, autor)
    elif acao == "apagar":
        pode, fazer = servicos.pode_editar_tarefa, lambda tarefa: servicos.apagar_tarefa(tarefa, autor) or True
    else:
        valores = _mudanca_em_lote(request, organizacao, acao)
        if valores is None:
            messages.error(request, _("Escolha o que fazer com as tarefas marcadas."))
            return voltar
        pode, fazer = servicos.pode_editar_tarefa, lambda tarefa: servicos.editar_tarefa(tarefa, autor, **valores(tarefa))
    permitidas = [tarefa for tarefa in tarefas if pode(membro, tarefa)]
    with transaction.atomic():
        alteradas = sum(1 for tarefa in permitidas if fazer(tarefa))
    if alteradas or permitidas:
        if acao == "apagar":
            texto = ngettext("%(total)s tarefa apagada.", "%(total)s tarefas apagadas.", alteradas)
        else:
            texto = ngettext("%(total)s tarefa alterada.", "%(total)s tarefas alteradas.", alteradas)
        messages.success(request, texto % {"total": alteradas})
    recusadas = len(tarefas) - len(permitidas)
    if recusadas:
        texto = ngettext(
            "%(total)s tarefa ficou como estava, porque você não pode mudá-la.",
            "%(total)s tarefas ficaram como estavam, porque você não pode mudá-las.",
            recusadas,
        )
        messages.error(request, texto % {"total": recusadas})
    return voltar


def _mudanca_em_lote(request, organizacao, acao):
    """What a bulk action changes, as a function from a task to its new values; None when what was sent makes no sense."""
    if acao == "prazo":
        try:
            prazo = parse_date(request.POST.get("prazo", ""))
        except ValueError:
            return None
        return (lambda tarefa: {"prazo": prazo}) if prazo else None
    if acao == "sem_prazo":
        return lambda tarefa: {"prazo": None}
    if acao == "responsavel":
        responsavel = None
        if request.POST.get("responsavel"):
            responsavel = get_object_or_404(pessoas_da_organizacao(organizacao), pk=_id(request.POST["responsavel"]))
        return lambda tarefa: {"responsavel": responsavel}
    if acao == "prioridade" and _id(request.POST.get("prioridade")) in Tarefa.Prioridade.values:
        prioridade = int(request.POST["prioridade"])
        return lambda tarefa: {"prioridade": prioridade}
    if acao in ("por_tag", "tirar_tag") and organizacao.recursos["tags_em_tarefas"]:
        tag = get_object_or_404(Tag, pk=_id(request.POST.get("tag")), organizacao=organizacao)
        if acao == "por_tag":
            return lambda tarefa: {"tags": list({*tarefa.tags.all(), tag})}
        return lambda tarefa: {"tags": [outra for outra in tarefa.tags.all() if outra != tag]}
    return None


def _form_de_virar_card(membro, tarefa, dados=None):
    """The card goes, unless the person says otherwise, to the first column of the flow the task's card is in (of the
    ones that take cards by hand)."""
    fluxos = Fluxo.objects.visiveis_para(membro).filter(arquivado=False).prefetch_related("colunas")
    do_card = consultas.colunas_do_card(membro, tarefa.card) if tarefa.card else []
    primeira = next(iter(consultas.colunas_a_mao(do_card[0].fluxo)), None) if do_card else None
    return VirarCardForm(dados, tarefa=tarefa, fluxos=fluxos, coluna=primeira, prefix="virar")


@require_POST
@com_organizacao(recurso="tarefa_vira_card")
def transformar_em_card(request, organizacao, membro, pk):
    tarefa = _tarefa_visivel(membro, pk)
    if not servicos.pode_transformar_em_card(membro, tarefa):
        raise PermissionDenied
    form = _form_de_virar_card(membro, tarefa, request.POST)
    if not form.is_valid():
        messages.error(request, _("Escolha uma coluna da lista."))
        return redirect("trabalho:tarefa", slug=organizacao.slug, pk=tarefa.pk)
    coluna = Coluna.objects.select_related("fluxo").get(pk=form.cleaned_data["coluna"]) if form.cleaned_data["coluna"] else None
    try:
        card = servicos.transformar_em_card(tarefa, membro, coluna=coluna, filho=form.cleaned_data.get("filho", False))
    except ValidationError as erro:
        messages.error(request, _mensagem(erro))
        return redirect("trabalho:tarefa", slug=organizacao.slug, pk=tarefa.pk)
    messages.success(request, _("A tarefa virou o card #%(numero)s.") % {"numero": card.numero})
    return redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)


@require_POST
@com_organizacao()
def alternar_tarefa(request, organizacao, membro, pk):
    """Completes or reopens the task. Without "tarefas.gerenciar", only the tasks assigned to the member."""
    tarefa = _tarefa_visivel(membro, pk)
    if not servicos.pode_concluir_tarefa(membro, tarefa):
        raise PermissionDenied
    if tarefa.concluida:
        servicos.reabrir_tarefa(tarefa, request.user)
    else:
        servicos.concluir_tarefa(tarefa, request.user)
    if request.htmx:
        na_pagina_do_card = request.POST.get("na_pagina_do_card") == "1"
        [tarefa] = preparar_tarefas(organizacao, [tarefa])
        contexto = {
            "tarefa": tarefa,
            "voltar": request.POST.get("voltar", ""),
            "esconder_card": na_pagina_do_card,
            "mostrar_responsavel": na_pagina_do_card,
        }
        return render(request, "trabalho/_tarefa.html", contexto)
    return _voltar(request, reverse("trabalho:tarefas", args=[organizacao.slug]))
