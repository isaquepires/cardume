from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from organizacoes.acesso import com_organizacao

from . import servicos
from .models import Notificacao


@com_organizacao(modulo="notificacoes")
def central(request, organizacao, membro):
    """What happened that concerns the person, newest first."""
    linhas = servicos.lista(membro)
    por_ler = any(notificacao.lida_em is None for notificacao, _linha in linhas)
    return render(request, "notificacoes/central.html", {"linhas": linhas, "por_ler": por_ler, "dias": servicos.GUARDAR.days})


@com_organizacao(modulo="notificacoes")
def abrir(request, organizacao, membro, pk):
    """Leads to what the notification is about, which counts as seen from now on."""
    notificacao = get_object_or_404(
        Notificacao.objects.select_related("organizacao", "autor", "card", "tarefa", "comentario"),
        pk=pk,
        organizacao=organizacao,
        destinatario=request.user,
        no_app=True,
    )
    caminho = servicos.abrir(membro, notificacao)
    if caminho is None:
        messages.warning(request, _("Isso não existe mais, ou você não vê mais."))
        return redirect("notificacoes:central", slug=organizacao.slug)
    return redirect(caminho)


@require_POST
@com_organizacao(modulo="notificacoes")
def marcar_como_lidas(request, organizacao, membro):
    servicos.marcar_como_lidas(membro)
    return redirect("notificacoes:central", slug=organizacao.slug)


@com_organizacao(modulo="notificacoes")
def nao_lidas(request, organizacao, membro):
    """The number on the bell, which its script asks for from time to time."""
    return JsonResponse({"total": servicos.nao_lidas(membro)})


@com_organizacao(modulo="notificacoes")
def preferencias(request, organizacao, membro):
    """What the person wants to be told about in this organization, in the app and by email."""
    if request.method == "POST":
        servicos.escolher(membro, por_email=request.POST.getlist("por_email"), no_app=request.POST.getlist("no_app"))
        messages.success(request, _("Notificações salvas."))
        return redirect("notificacoes:preferencias", slug=organizacao.slug)
    sem_email, sem_app = servicos.desligados(membro), servicos.fora_do_app(membro)
    avisos = [
        (aviso, aviso.codigo not in sem_app, aviso.codigo not in sem_email) for aviso in servicos.tipos(organizacao)
    ]
    return render(request, "notificacoes/preferencias.html", {"avisos": avisos})
