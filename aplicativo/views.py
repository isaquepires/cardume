"""How to install the app and its settings, for members; and, outside any organization, the files the browser asks
for on its own: the manifest, the icons, the service worker and the page shown without a connection."""

import hashlib
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_safe

from organizacoes import vocabulario
from organizacoes.acesso import com_organizacao

from . import icones, servicos
from .forms import AplicativoForm


@com_organizacao(modulo="aplicativo")
def instalar(request, organizacao, membro):
    """What the app is and how to install it in each kind of device."""
    aplicativo = servicos.aplicativo_de(organizacao)
    return render(
        request,
        "aplicativo/instalar.html",
        {"nome_do_aplicativo": aplicativo.nome_curto or organizacao.nome, "icone": servicos.endereco_do_icone(organizacao, 192)},
    )


@com_organizacao(modulo="aplicativo", admin=True)
def configurar(request, organizacao, membro):
    aplicativo = servicos.aplicativo_de(organizacao)
    enviou = request.method == "POST"
    form = AplicativoForm(request.POST if enviou else None, request.FILES if enviou else None, aplicativo=aplicativo)
    if enviou and form.is_valid():
        servicos.configurar(organizacao, **form.cleaned_data, por=request.user)
        messages.success(request, _("Aplicativo salvo. Quem já instalou recebe a mudança em alguns dias."))
        return redirect("aplicativo:configurar", slug=organizacao.slug)
    contexto = {
        "form": form,
        "nome_do_aplicativo": aplicativo.nome_curto or organizacao.nome,
        "icone": servicos.endereco_do_icone(organizacao, 192),
        "icone_com_margem": servicos.endereco_do_icone(organizacao, 192, True),
    }
    return render(request, "aplicativo/configurar.html", contexto)


# Outside any organization


def _no_idioma_do_endereco(view):
    """These addresses are asked for without cookies, or kept by the browser: `?idioma=` says the language."""

    @wraps(view)
    def envolvida(request, *args, **kwargs):
        idioma = request.GET.get("idioma")
        if idioma not in dict(settings.LANGUAGES):
            idioma = translation.get_language()
        with translation.override(idioma):
            return view(request, *args, **kwargs)

    return envolvida


def _da_chave(view):
    @require_safe
    @wraps(view)
    def envolvida(request, chave, *args, **kwargs):
        organizacao = servicos.da_chave(chave)
        do_dominio = request.organizacao_do_dominio
        if organizacao is None or (do_dominio is not None and do_dominio != organizacao):
            raise Http404
        return view(request, organizacao, *args, **kwargs)

    return envolvida


@_no_idioma_do_endereco
@_da_chave
def manifesto(request, organizacao):
    with vocabulario.ativar(organizacao):
        resposta = JsonResponse(servicos.manifesto(organizacao), content_type="application/manifest+json")
    resposta["Cache-Control"] = "private, max-age=600"
    return resposta


@_da_chave
def icone(request, organizacao, versao, lado, mascara=False):
    if lado not in icones.LADOS:
        raise Http404
    if versao != servicos.versao(organizacao):
        return redirect(servicos.endereco_do_icone(organizacao, lado, mascara))
    resposta = HttpResponse(servicos.icone(organizacao, lado, mascara), content_type="image/png")
    resposta["Cache-Control"] = "public, max-age=31536000, immutable"
    return resposta


@require_safe
@_no_idioma_do_endereco
def sem_conexao(request):
    """What the app shows when there is no connection; the service worker keeps a copy. The same for everyone."""
    return render(request, "aplicativo/sem_conexao.html")


@require_safe
@_no_idioma_do_endereco
def trabalhador(request):
    """The service worker. It covers the whole site, which its address alone would not allow."""
    pagina = render_to_string("aplicativo/sem_conexao.html")
    contexto = {
        "endereco": f"{reverse('aplicativo-geral:sem_conexao')}?idioma={translation.get_language()}",
        # the browser installs the worker again when its file changes, and it changes with the page it keeps
        "versao": hashlib.sha256(pagina.encode()).hexdigest()[:12],
    }
    resposta = render(request, "aplicativo/trabalhador.js", contexto, content_type="text/javascript; charset=utf-8")
    resposta["Service-Worker-Allowed"] = "/"
    resposta["Cache-Control"] = "no-cache"
    return resposta
