"""The team's side of the portal: its settings, what each card shows, the conversations and who comes in."""

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from contatos.models import Contato
from organizacoes.acesso import com_organizacao
from trabalho.models import Card

from . import servicos
from .forms import PortalForm, PublicacaoForm, RecadoForm
from .models import Acesso, Publicacao, Recado


@com_organizacao(admin=True, modulo="portal")
def configurar(request, organizacao, membro):
    portal = servicos.portal_de(organizacao)
    inicial = {
        "boas_vindas": portal.boas_vindas, "coluna": portal.coluna_id, "lider": portal.lider_id, "mostrar_etapa": portal.mostrar_etapa
    }
    form = PortalForm(request.POST or None, organizacao=organizacao, initial=inicial)
    if request.method == "POST" and form.is_valid():
        servicos.configurar(portal, **form.cleaned_data, por=request.user)
        messages.success(request, _("Portal do cliente salvo."))
        return redirect("portal:configurar", slug=organizacao.slug)
    contexto = {
        "form": form,
        "endereco": servicos.endereco_do_portal(organizacao),
        "acessos": Acesso.objects.filter(organizacao=organizacao).select_related("contato__empresa"),
        "publicados": Publicacao.objects.filter(card__organizacao=organizacao, no_ar=True).count(),
    }
    return render(request, "portal/configurar.html", contexto)


# A card in the portal


@com_organizacao(modulo="portal", permissao="portal.ver")
def card(request, organizacao, membro, numero):
    """What the card shows in the portal, who sees it and the conversation."""
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    publicacao = Publicacao.objects.filter(card=card).select_related("fluxo", "card").first()
    pode_publicar = membro.pode("portal.publicar")
    acao = request.POST.get("acao") if request.method == "POST" else None
    if request.method == "POST" and not pode_publicar:
        raise PermissionDenied
    instancia = publicacao or Publicacao(card=card, titulo=card.titulo)
    form = PublicacaoForm(request.POST if acao == "publicar" else None, instance=instancia, card=card, membro=membro)
    form_do_recado = RecadoForm(request.POST if acao == "escrever" else None, card=card)
    if acao == "publicar" and form.is_valid():
        no_ar = publicacao is not None and publicacao.no_ar
        try:
            servicos.publicar(card, request.user, **form.dados)
        except ValidationError as erro:
            form.add_error(None, erro)
        else:
            messages.success(request, _("O que aparece no portal foi salvo.") if no_ar else _("Card publicado no portal do cliente."))
            return redirect("portal:card", slug=organizacao.slug, numero=card.numero)
    if acao == "escrever" and form_do_recado.is_valid():
        try:
            recado = servicos.escrever(card, request.user, form_do_recado.cleaned_data["texto"], form_do_recado.cleaned_data["arquivos"])
        except ValidationError as erro:
            form_do_recado.add_error(None, erro)
        else:
            messages.success(request, _("Mensagem enviada ao portal."))
            destino = redirect("portal:card", slug=organizacao.slug, numero=card.numero)
            destino["Location"] += f"#recado-{recado.pk}"
            return destino
    if publicacao is not None:
        # the form writes on the instance even when it is refused
        publicacao = Publicacao.objects.select_related("fluxo", "card").get(pk=publicacao.pk)
    contexto = {
        "card": card,
        "publicacao": publicacao,
        "no_ar": publicacao is not None and publicacao.no_ar,
        "form": form,
        "form_do_recado": form_do_recado,
        "pode_publicar": pode_publicar,
        "pode_dar_acesso": membro.pode("portal.acessos"),
        "pode_ver_contatos": membro.pode("contatos.ver"),
        "quem_ve": servicos.quem_ve(card),
        "recados": card.recados_do_portal.select_related("autor", "contato").prefetch_related("arquivos"),
    }
    return render(request, "portal/card.html", contexto)


@require_POST
@com_organizacao(modulo="portal", permissao="portal.publicar")
def tirar(request, organizacao, membro, numero):
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    servicos.tirar_do_portal(card, request.user)
    messages.success(request, _("O card saiu do portal do cliente. A conversa fica guardada aqui."))
    return redirect("portal:card", slug=organizacao.slug, numero=card.numero)


@require_POST
@com_organizacao(modulo="portal", permissao="portal.publicar")
def apagar_recado(request, organizacao, membro, pk):
    """People take back their own messages; admins, anyone's."""
    recado = get_object_or_404(Recado.objects.select_related("card"), card__in=Card.objects.visiveis_para(membro), pk=pk)
    if recado.autor_id != request.user.pk and not membro.e_admin:
        raise PermissionDenied
    servicos.apagar_recado(recado, request.user)
    messages.success(request, _("Mensagem apagada, aqui e no portal."))
    return redirect("portal:card", slug=organizacao.slug, numero=recado.card.numero)


# Who comes in


def _contato(organizacao, membro, pk):
    if not membro.pode("contatos.ver"):
        raise PermissionDenied
    return get_object_or_404(Contato.objects.select_related("organizacao"), organizacao=organizacao, pk=pk)


def _voltar(request, contato):
    destino = request.POST.get("voltar", "")
    if destino and url_has_allowed_host_and_scheme(destino, {request.get_host()}):
        return redirect(destino)
    return redirect("contatos:contato", slug=contato.organizacao.slug, pk=contato.pk)


@require_POST
@com_organizacao(modulo="portal", permissao="portal.acessos")
def dar_acesso(request, organizacao, membro, pk):
    contato = _contato(organizacao, membro, pk)
    try:
        saiu = servicos.dar_acesso(contato, request.user)
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    else:
        if saiu:
            messages.success(request, _("Convite do portal enviado a %(nome)s.") % {"nome": contato.nome})
        else:
            messages.warning(
                request,
                _("%(nome)s já tem acesso, mas o e-mail com o convite não saiu. Mande de novo em instantes.") % {"nome": contato.nome},
            )
    return _voltar(request, contato)


@require_POST
@com_organizacao(modulo="portal", permissao="portal.acessos")
def tirar_acesso(request, organizacao, membro, pk):
    contato = _contato(organizacao, membro, pk)
    servicos.tirar_acesso(contato, request.user)
    messages.success(request, _("%(nome)s não entra mais no portal.") % {"nome": contato.nome})
    return _voltar(request, contato)
