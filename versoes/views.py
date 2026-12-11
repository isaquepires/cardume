from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import conditional_escape
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from organizacoes.acesso import com_organizacao
from trabalho.models import Card

from . import servicos
from .models import Versao


@com_organizacao(modulo="versoes")
def historico(request, organizacao, membro, numero):
    """The card's description versions, newest first, each with what changed from the one before."""
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    versoes = list(Versao.objects.filter(card=card).select_related("autor"))
    linhas = []
    for indice, versao in enumerate(versoes):
        anterior = versoes[indice + 1] if indice + 1 < len(versoes) else None
        # the oldest one has nothing to compare with: it shows as plain text
        mudancas = servicos.comparar(anterior.texto, versao.texto) if anterior else conditional_escape(versao.texto)
        linhas.append({"versao": versao, "mudancas": mudancas, "atual": indice == 0})
    return render(request, "versoes/historico.html", {"card": card, "linhas": linhas})


@require_POST
@com_organizacao(modulo="versoes", permissao="cards.editar")
def restaurar(request, organizacao, membro, pk):
    versao = get_object_or_404(
        Versao.objects.filter(card__in=Card.objects.visiveis_para(membro)).select_related("card"), pk=pk
    )
    if servicos.restaurar(versao, request.user):
        quando = date_format(timezone.localtime(versao.criada_em), "SHORT_DATETIME_FORMAT")
        messages.success(request, _("A descrição voltou ao texto de %(quando)s.") % {"quando": quando})
    return redirect("trabalho:card", slug=organizacao.slug, numero=versao.card.numero)
