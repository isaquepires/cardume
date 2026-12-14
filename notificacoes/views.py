from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from organizacoes.acesso import com_organizacao

from . import servicos


@com_organizacao(modulo="notificacoes")
def preferencias(request, organizacao, membro):
    """What the person wants to be told about by email in this organization."""
    if request.method == "POST":
        servicos.escolher(membro, request.POST.getlist("avisos"))
        messages.success(request, _("Notificações salvas."))
        return redirect("notificacoes:preferencias", slug=organizacao.slug)
    fora = servicos.desligados(membro)
    avisos = [(aviso, aviso.codigo not in fora) for aviso in servicos.tipos(organizacao)]
    return render(request, "notificacoes/preferencias.html", {"avisos": avisos})
