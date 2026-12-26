"""The pages the contacts see. None of them takes a member's account into consideration: `do_contato` says who it is."""

from dataclasses import replace

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from arquivos.models import Arquivo
from arquivos.views import servir
from modulos.registro import ligado
from organizacoes.marca import marca_da
from organizacoes.views import servir_logo

from . import novidades, servicos
from .acesso import do_contato, do_portal, esquecer, guardar, quem_entrou
from .forms import EntrarForm, PedidoForm, RespostaForm
from .models import Publicacao

NOVIDADES_NO_INICIO = 12


class RespondeAntes(HttpResponseRedirect):
    """Does something only after the browser has its answer (the server closes the response once it is sent), so how
    long it takes tells nothing."""

    def __init__(self, destino, depois):
        super().__init__(destino)
        self._depois = depois

    def close(self):
        depois, self._depois = self._depois, None
        try:
            if depois is not None:
                depois()
        finally:
            super().close()  # which also gives the database connection back


def _pagina(request, organizacao, modelo, contexto=None, status=200):
    """Draws a page with the organization's brand and without its menu, which is for members."""
    marca = marca_da(organizacao, organizacao)
    if marca.logo:
        marca = replace(marca, logo=reverse("portal-geral:logo", args=[organizacao.slug, organizacao.versao_do_logo]))
    return render(request, modelo, {"marca": marca, "da_casa": organizacao, "organizacao": None, **(contexto or {})}, status=status)


def _pagina_do_contato(request, acesso, modelo, contexto, status=200):
    portal = contexto.pop("portal", None) or servicos.portal_de(acesso.organizacao)
    contexto = {"acesso": acesso, "contato": acesso.contato, "recebe_pedidos": portal.coluna_id is not None, **contexto}
    return _pagina(request, acesso.organizacao, modelo, contexto, status)


def raiz(request):
    """On an organization's own domain, /portal/ is enough."""
    organizacao = request.organizacao_do_dominio
    if organizacao is None or not ligado(organizacao, "portal"):
        raise Http404
    return redirect("portal-geral:inicio", slug=organizacao.slug)


@do_portal
def logo(request, organizacao, versao):
    return servir_logo(organizacao, versao, rota="portal-geral:logo")


# Coming in


def _assunto_pedido(valor):
    """The number of the card the person was going to, from the address; 0 for none."""
    return int(valor) if valor and valor.isdecimal() and len(valor) < 10 else 0


@do_portal
def entrar(request, organizacao):
    """Asks for the email and says the same thing whether it has access or not."""
    if quem_entrou(request, organizacao) is not None:
        return redirect("portal-geral:inicio", slug=organizacao.slug)
    form = EntrarForm(request.POST or None)
    assunto = _assunto_pedido(request.POST.get("assunto") or request.GET.get("assunto"))
    if request.method == "POST" and form.is_valid():
        enviar = servicos.pedir_entrada(organizacao, form.cleaned_data["email"], assunto)
        return RespondeAntes(f"{request.path}?enviado=1", enviar)
    contexto = {"form": form, "enviado": "enviado" in request.GET, "assunto": assunto, "minutos": int(servicos.VALIDADE.total_seconds() // 60)}
    return _pagina(request, organizacao, "portal/entrar.html", contexto)


@do_portal
def entrada(request, organizacao, chave):
    """The link of the email. Opening it is not enough, since mail filters open links to look at them: the person
    presses a button."""
    assunto = _assunto_pedido(request.GET.get("assunto"))
    if request.method == "POST":
        acesso = servicos.entrar(organizacao, chave)
        if acesso is not None:
            guardar(request, acesso)
            if assunto:
                return redirect("portal-geral:assunto", slug=organizacao.slug, numero=assunto)
            return redirect("portal-geral:inicio", slug=organizacao.slug)
    valida = servicos.entrada_valida(organizacao, chave)
    if valida is None and quem_entrou(request, organizacao) is not None:
        # an old email opened again by someone who is already in
        return redirect("portal-geral:inicio", slug=organizacao.slug)
    return _pagina(request, organizacao, "portal/entrada.html", {"entrada": valida}, status=200 if valida else 410)


@require_POST
@do_portal
def sair(request, organizacao):
    esquecer(request, organizacao)
    return redirect("portal-geral:entrar", slug=organizacao.slug)


# Following


@do_contato
def inicio(request, acesso):
    assuntos = novidades.assuntos_do_contato(acesso.contato)
    portal = servicos.portal_de(acesso.organizacao)
    contexto = {
        "portal": portal,
        "boas_vindas": portal.boas_vindas,
        "em_andamento": [assunto for assunto in assuntos if assunto.em_andamento],
        "encerrados": [assunto for assunto in assuntos if not assunto.em_andamento],
        "novidades": novidades.listar(assuntos, NOVIDADES_NO_INICIO),
    }
    return _pagina_do_contato(request, acesso, "portal/inicio.html", contexto)


def _publicacao(acesso, numero):
    publicacoes = Publicacao.objects.do_contato(acesso.contato).select_related(
        "card__organizacao", "card__lider", "card__criado_por", "fluxo"
    )
    return get_object_or_404(publicacoes, card__numero=numero)


@do_contato
def assunto(request, acesso, numero):
    """A card, as the contact sees it, with its conversation."""
    publicacao = _publicacao(acesso, numero)
    form = RespostaForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            recado = servicos.responder(acesso, publicacao.card, form.cleaned_data["texto"], request.FILES.getlist("arquivos"))
        except ValidationError as erro:
            form.add_error(None, erro)
        else:
            messages.success(request, _("Mensagem enviada."))
            destino = redirect("portal-geral:assunto", slug=acesso.organizacao.slug, numero=numero)
            destino["Location"] += f"#recado-{recado.pk}"
            return destino
    (visto,) = novidades.montar([publicacao])
    contexto = {"assunto": visto, "novidades": novidades.listar([visto])[::-1], "form": form}
    return _pagina_do_contato(request, acesso, "portal/assunto.html", contexto)


@do_contato
def arquivo(request, acesso, numero, pk):
    """A file of a message in the portal; the card's other files stay with the team."""
    publicacao = _publicacao(acesso, numero)
    return servir(
        get_object_or_404(
            Arquivo.objects.filter(card=publicacao.card, pk__in=publicacao.card.recados_do_portal.values("arquivos")), pk=pk
        )
    )


@do_contato
def pedido(request, acesso):
    portal = servicos.portal_de(acesso.organizacao)
    if portal.coluna is None:
        raise Http404
    form = PedidoForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            card = servicos.pedir(
                acesso, portal, form.cleaned_data["titulo"], form.cleaned_data["texto"], request.FILES.getlist("arquivos")
            )
        except ValidationError as erro:
            form.add_error(None, erro)
        else:
            messages.success(request, _("Pedido enviado. Você acompanha por aqui."))
            return redirect("portal-geral:assunto", slug=acesso.organizacao.slug, numero=card.numero)
    return _pagina_do_contato(request, acesso, "portal/pedido.html", {"portal": portal, "form": form})


# Emails


@require_POST
@do_contato
def escolher_avisos(request, acesso):
    quer = request.POST.get("avisos") == "sim"
    servicos.escolher_avisos(acesso, quer)
    messages.success(request, _("Você vai receber as novidades por e-mail.") if quer else _("Você não vai mais receber as novidades por e-mail."))
    return redirect("portal-geral:inicio", slug=acesso.organizacao.slug)


@do_portal
def avisos(request, organizacao, assinado):
    """The link at the end of each email, to stop them without coming in."""
    acesso = servicos.acesso_do_link_dos_avisos(organizacao, assinado)
    if acesso is None:
        raise Http404
    if request.method == "POST":
        servicos.escolher_avisos(acesso, False)
    return _pagina(request, organizacao, "portal/avisos.html", {"acesso_dos_avisos": acesso})
