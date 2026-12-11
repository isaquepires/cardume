from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _

from organizacoes.acesso import com_organizacao
from trabalho.models import Tarefa

from . import servicos
from .forms import RecorrenciaForm
from .models import Recorrencia


def _destino(request, organizacao, tarefa):
    voltar = request.POST.get("voltar") or request.GET.get("voltar", "")
    if voltar and url_has_allowed_host_and_scheme(voltar, allowed_hosts={request.get_host()}):
        return voltar
    if tarefa.card_id:
        return reverse("trabalho:card", args=[organizacao.slug, tarefa.card.numero])
    return reverse("trabalho:tarefas", args=[organizacao.slug])


@com_organizacao(modulo="recorrencia")
def tarefa(request, organizacao, membro, pk):
    """Makes a task repeat, changes how, or stops it."""
    tarefa = get_object_or_404(Tarefa.objects.visiveis_para(membro).select_related("card"), pk=pk)
    if not servicos.pode_mudar(membro, tarefa):
        raise PermissionDenied
    destino = _destino(request, organizacao, tarefa)
    if tarefa.concluida:
        messages.error(request, _("Só uma tarefa aberta pode se repetir."))
        return redirect(destino)
    regra = Recorrencia.objects.filter(tarefa=tarefa).first()

    if request.method == "POST" and request.POST.get("acao") == "parar":
        servicos.parar(tarefa)
        messages.success(request, _("A tarefa %(titulo)s não se repete mais.") % {"titulo": tarefa.titulo})
        return redirect(destino)

    form = RecorrenciaForm(request.POST or None, tarefa=tarefa, regra=regra)
    if request.method == "POST" and form.is_valid():
        unidade, intervalo = form.regra()
        regra = servicos.repetir(tarefa, unidade, intervalo, form.cleaned_data["termina_em"])
        messages.success(
            request,
            _("A tarefa %(titulo)s se repete %(quando)s.") % {"titulo": tarefa.titulo, "quando": regra.descricao()},
        )
        return redirect(destino)
    exemplos = None
    if regra is not None:
        depois_de = tarefa.prazo or regra.inicio
        exemplos = [regra.proxima(depois_de, timezone.localdate())]
        exemplos.append(regra.proxima(exemplos[0], exemplos[0]))
    return render(
        request,
        "recorrencia/tarefa.html",
        {"tarefa": tarefa, "regra": regra, "form": form, "destino": destino, "exemplos": exemplos},
    )
