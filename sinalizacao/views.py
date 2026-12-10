from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from organizacoes.acesso import com_organizacao
from trabalho.models import Fluxo

from . import regras, servicos
from .forms import ConfiguracaoForm


@com_organizacao(modulo="sinalizacao", permissao="fluxos.configurar")
def fluxo(request, organizacao, membro, fluxo):
    """When the flow's cards turn yellow or red."""
    fluxo = get_object_or_404(Fluxo.objects.visiveis_para(membro), pk=fluxo)
    configuracao = regras.configuracoes({fluxo.pk})[fluxo.pk]
    form = ConfiguracaoForm(request.POST or None, instance=configuracao)
    if request.method == "POST" and form.is_valid():
        servicos.salvar_configuracao(fluxo, form.cleaned_data, por=request.user)
        messages.success(request, _("Sinais de cor salvos."))
        return redirect("trabalho:quadro", slug=organizacao.slug, pk=fluxo.pk)
    return render(request, "sinalizacao/fluxo.html", {"fluxo": fluxo, "form": form})
