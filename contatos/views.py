import json

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import Lower
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from modulos.campos.formularios import ValoresForm
from organizacoes.acesso import com_organizacao
from trabalho.models import Card, Evento

from . import campos as campos_proprios
from . import servicos
from .forms import CampoForm, ContatoForm, ContatoRapidoForm, EmailForm, OpcoesFormSet
from .models import CampoDeContato, Contato, GrupoDeContatos, Mensagem


def _contato(organizacao, pk):
    return get_object_or_404(Contato.objects.select_related("empresa"), organizacao=organizacao, pk=pk)


@com_organizacao(modulo="contatos", permissao="contatos.ver")
def lista(request, organizacao, membro):
    """The organization's contacts, with a search and filters by group and type."""
    filtros = {"q": request.GET.get("q", "").strip(), "grupo": request.GET.get("grupo", ""), "tipo": request.GET.get("tipo", "")}
    contatos = (
        Contato.objects.filter(organizacao=organizacao)
        .buscar(filtros["q"])
        .select_related("empresa")
        .annotate(total_de_cards=Count("cards", distinct=True))
        # an aggregation leaves the model's ordering out: sort here, letters before case
        .order_by(Lower("nome"), "pk")
    )
    if filtros["grupo"].isdigit():
        contatos = contatos.filter(grupos=int(filtros["grupo"]))
    if filtros["tipo"] in Contato.Tipo.values:
        contatos = contatos.filter(tipo=filtros["tipo"])
    pagina = Paginator(contatos, 50).get_page(request.GET.get("pagina"))
    colunas = [campo for campo in campos_proprios.campos(organizacao) if campo.na_lista]
    valores = campos_proprios.valores(pagina.object_list, colunas)
    for contato in pagina.object_list:
        contato.nas_colunas = [valores[contato.pk].get(campo.pk) for campo in colunas]
    grupos = GrupoDeContatos.objects.filter(organizacao=organizacao).annotate(total=Count("contatos"))
    return render(
        request,
        "contatos/lista.html",
        {
            "pagina": pagina,
            "filtros": filtros,
            "grupos": grupos,
            "tipos": Contato.Tipo.choices,
            "filtrando": any(filtros.values()),
            "colunas": colunas,
        },
    )


@com_organizacao(modulo="contatos", permissao="contatos.ver")
def contato(request, organizacao, membro, pk=None):
    """A contact's page: its details, the cards about it (and, for a company, about its people) and their latest
    timeline lines; whoever may manage contacts also edits it here. Without a pk, a new contact."""
    contato = _contato(organizacao, pk) if pk is not None else None
    pode_gerenciar = membro.pode("contatos.gerenciar")
    if contato is None and not pode_gerenciar:
        raise PermissionDenied
    campos = campos_proprios.campos(organizacao)
    valores = campos_proprios.valores([contato], campos)[contato.pk] if contato else {}
    form = ContatoForm(request.POST or None, instance=contato, organizacao=organizacao)
    proprios = ValoresForm(request.POST or None, campos=campos, valores=valores, organizacao=organizacao)
    if request.method == "POST":
        if not pode_gerenciar:
            raise PermissionDenied
        if form.is_valid() & proprios.is_valid():
            dados = (form.campos(), form.cleaned_data["grupos"], proprios.valores())
            try:
                if contato is None:
                    contato = servicos.criar_contato(organizacao, *dados)
                else:
                    servicos.alterar_contato(contato, *dados)
            except ValidationError as erro:
                form.add_error(None, erro)
            else:
                messages.success(request, _("Contato %(nome)s salvo.") % {"nome": contato.nome})
                return redirect("contatos:contato", slug=organizacao.slug, pk=contato.pk)
    if contato is None:
        contexto = {"contato": None, "form": form, "proprios": proprios, "pode_gerenciar": True}
        return render(request, "contatos/contato.html", contexto)

    visiveis = Card.objects.visiveis_para(membro)
    do_contato = Q(contatos=contato)
    if contato.tipo == Contato.Tipo.EMPRESA:
        do_contato |= Q(contatos__empresa=contato)
    cards = visiveis.filter(do_contato).distinct().prefetch_related("vinculos__fluxo", "vinculos__coluna").order_by("-atualizado_em")
    eventos = (
        Evento.objects.filter(card__in=cards)
        .exclude(tipo=Evento.Tipo.TAREFA_CRIADA)
        .select_related("autor", "card", "fluxo", "de_coluna", "para_coluna")[:20]
    )
    do_contato_ou_pessoas = Q(contatos=contato)
    if contato.tipo == Contato.Tipo.EMPRESA:
        do_contato_ou_pessoas |= Q(contatos__empresa=contato)
    mensagens = (
        Mensagem.objects.filter(do_contato_ou_pessoas, card__in=visiveis)
        .distinct()
        .select_related("card", "enviada_por")
        .order_by("-enviada_em", "-pk")[:20]
    )
    contexto = {
        "contato": contato,
        "form": form,
        "proprios": proprios,
        "valores": [valor for campo in campos if (valor := valores.get(campo.pk)) and valor.mostrar()],
        "pode_gerenciar": pode_gerenciar,
        "cards": cards,
        "eventos": eventos,
        "mensagens": mensagens,
        "pessoas": contato.pessoas.all() if contato.tipo == Contato.Tipo.EMPRESA else None,
    }
    return render(request, "contatos/contato.html", contexto)


@require_POST
@com_organizacao(modulo="contatos", permissao="contatos.gerenciar")
def apagar(request, organizacao, membro, pk):
    contato = _contato(organizacao, pk)
    servicos.apagar_contato(contato, por=request.user)
    messages.success(request, _("Contato apagado. Os cards dele continuam."))
    return redirect("contatos:lista", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="contatos", permissao="contatos.gerenciar")
def exportar(request, organizacao, membro, pk):
    """The contact's data as a JSON file, for when the person asks what the organization keeps about them."""
    contato = _contato(organizacao, pk)
    dados = servicos.exportar_contato(contato, por=request.user)
    resposta = HttpResponse(json.dumps(dados, ensure_ascii=False, indent=2), content_type="application/json")
    resposta["Content-Disposition"] = f'attachment; filename="contato-{contato.pk}-{slugify(contato.nome)}.json"'
    return resposta


@require_POST
@com_organizacao(modulo="contatos", permissao="contatos.gerenciar")
def grupos(request, organizacao, membro):
    """Creates a group of contacts, or deletes one."""
    if request.POST.get("acao") == "apagar":
        grupo = get_object_or_404(GrupoDeContatos, organizacao=organizacao, pk=request.POST.get("grupo") or 0)
        servicos.apagar_grupo(grupo)
        messages.success(request, _("Grupo %(nome)s apagado. Os contatos dele continuam.") % {"nome": grupo.nome})
    else:
        try:
            grupo = servicos.criar_grupo(organizacao, request.POST.get("nome", ""))
        except ValidationError as erro:
            messages.error(request, " ".join(erro.messages))
        else:
            messages.success(request, _("Grupo %(nome)s criado.") % {"nome": grupo.nome})
    return redirect("contatos:lista", slug=organizacao.slug)


@com_organizacao(modulo="contatos", permissao="contatos.configurar")
def campos(request, organizacao, membro):
    """The custom fields of the organization's contacts."""
    return render(request, "contatos/campos.html", {"campos": campos_proprios.campos(organizacao)})


@com_organizacao(modulo="contatos", permissao="contatos.configurar")
def campo(request, organizacao, membro, pk=None):
    """Creates, changes or deletes a custom field of the contacts."""
    campo = get_object_or_404(CampoDeContato, organizacao=organizacao, pk=pk) if pk is not None else None
    voltar = redirect("contatos:campos", slug=organizacao.slug)
    if request.method == "POST" and campo is not None and request.POST.get("acao") == "apagar":
        campos_proprios.apagar_campo(campo, por=request.user)
        messages.success(request, _("Campo %(nome)s apagado.") % {"nome": campo.nome})
        return voltar

    dados = request.POST if request.method == "POST" else None
    form = CampoForm(dados, instance=campo, organizacao=organizacao)
    opcoes = OpcoesFormSet(dados, instance=campo or CampoDeContato(), prefix="opcoes")
    if dados is not None and form.is_valid():
        opcoes.exigir = form.cleaned_data["tipo"] in CampoDeContato.COM_OPCOES
        if not opcoes.exigir or opcoes.is_valid():
            campo = campos_proprios.salvar_campo(form, opcoes, por=request.user)
            messages.success(request, _("Campo %(nome)s salvo.") % {"nome": campo.nome})
            return voltar
    return render(request, "contatos/campo.html", {"campo": campo, "form": form, "opcoes": opcoes})


@require_POST
@com_organizacao(modulo="contatos", permissao="cards.editar")
def do_card(request, organizacao, membro, numero):
    """Links a contact to the card (an existing one, or a new one made with a name and an email), or unlinks one."""
    if not membro.pode("contatos.ver"):
        raise PermissionDenied
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    voltar = redirect("trabalho:card", slug=organizacao.slug, numero=card.numero)
    acao = request.POST.get("acao")
    if acao == "tirar":
        servicos.desvincular(card, _contato(organizacao, request.POST.get("contato") or 0), request.user)
        return voltar
    if acao == "novo":
        if not membro.pode("contatos.gerenciar"):
            raise PermissionDenied
        form = ContatoRapidoForm(request.POST)
        if not form.is_valid():
            messages.error(request, _("Escreva o nome do contato e, se tiver, um email válido."))
            return voltar
        contato = servicos.criar_contato(organizacao, form.cleaned_data)
    else:
        contato = _contato(organizacao, request.POST.get("contato") or 0)
    servicos.vincular(card, contato, request.user)
    messages.success(request, _("%(nome)s está ligado ao card.") % {"nome": contato.nome})
    return voltar


ACHADOS = 8


@com_organizacao(modulo="contatos", permissao="cards.editar")
def procurar(request, organizacao, membro, numero):
    """The contacts that match a text and the card does not have yet, to link one when they are too many to list."""
    if not membro.pode("contatos.ver"):
        raise PermissionDenied
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    busca = request.GET.get("q", "").strip()
    achados = []
    if busca:
        outros = Contato.objects.filter(organizacao=organizacao).exclude(cards=card).select_related("empresa")
        achados = list(outros.buscar(busca)[: ACHADOS + 1])
    contexto = {"card": card, "busca": busca, "contatos": achados[:ACHADOS], "mais": len(achados) > ACHADOS}
    return render(request, "contatos/_achados.html" if request.htmx else "contatos/procurar.html", contexto)


@com_organizacao(modulo="contatos", permissao="contatos.ver")
def emails(request, organizacao, membro, numero):
    """A card's email conversation with its contacts, and a new email for whoever may send them."""
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    pode_enviar = membro.pode("contatos.enviar_email")
    mensagens = list(card.mensagens.select_related("enviada_por").prefetch_related("contatos"))
    assunto = card.titulo
    if mensagens:
        assunto = mensagens[-1].assunto
        if not assunto.lower().startswith("re:"):
            assunto = f"Re: {assunto}"
    form = EmailForm(request.POST or None, card=card, initial={"assunto": assunto})
    if request.method == "POST":
        if not pode_enviar:
            raise PermissionDenied
        if form.is_valid():
            dados = form.cleaned_data
            try:
                servicos.enviar_email(
                    card, dados["para"], dados["assunto"], dados["corpo"], request.user, copia=dados["copia"]
                )
            except ValidationError as erro:
                form.add_error(None, erro)
            else:
                messages.success(request, _("E-mail enviado."))
                return redirect("contatos:emails", slug=organizacao.slug, numero=card.numero)
    contexto = {
        "card": card,
        "mensagens": mensagens,
        "form": form,
        "pode_enviar": pode_enviar,
        "resposta": servicos.endereco_de_resposta(card, request.user),
    }
    return render(request, "contatos/emails.html", contexto)
