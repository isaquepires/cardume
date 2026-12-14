from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _

from contatos.models import Mensagem
from organizacoes.acesso import com_organizacao
from trabalho.models import Card

from . import servicos
from .forms import CaixaForm


@com_organizacao(modulo="atendimento", permissao="atendimento.ver")
def caixa(request, organizacao, membro):
    """The inbox's address and setup, and the latest emails it took in, on the cards the person sees."""
    caixa = servicos.caixa_de(organizacao)
    pode_configurar = membro.pode("atendimento.configurar")
    inicial = {"coluna": caixa.coluna_id, "lider": caixa.lider_id, "ativa": caixa.ativa}
    form = CaixaForm(request.POST or None, organizacao=organizacao, initial=inicial)
    if request.method == "POST":
        if not pode_configurar:
            raise PermissionDenied
        if form.is_valid():
            dados = form.cleaned_data
            servicos.configurar(caixa, dados["coluna"], dados["lider"], dados["ativa"], por=request.user)
            messages.success(request, _("Caixa de atendimento salva."))
            return redirect("atendimento:caixa", slug=organizacao.slug)
    recebidas = (
        Mensagem.objects.filter(
            organizacao=organizacao, direcao=Mensagem.Direcao.RECEBIDA, card__in=Card.objects.visiveis_para(membro)
        )
        .select_related("card")
        .prefetch_related("contatos")
        .order_by("-enviada_em", "-pk")[:30]
    )
    contexto = {
        "caixa": caixa,
        "configurada": servicos.configurada(),
        "endereco": servicos.endereco(caixa) if servicos.configurada() else "",
        "form": form,
        "pode_configurar": pode_configurar,
        "recebidas": recebidas,
    }
    return render(request, "atendimento/caixa.html", contexto)
