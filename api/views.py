from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from organizacoes.acesso import com_organizacao

from . import servicos
from .forms import ChaveForm
from .models import ChaveDeApi

MAXIMO_DE_CHAVES_ATIVAS = 20
DOCUMENTACAO = "https://github.com/isaquepires/cardume/blob/main/docs/API.md"


@com_organizacao(modulo="api", permissao="api.usar")
def chaves(request, organizacao, membro):
    """The person's keys, a form to create one and, for admins, everyone else's keys."""
    minhas = ChaveDeApi.objects.filter(organizacao=organizacao, usuario=request.user)
    form = ChaveForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if sum(chave.ativa for chave in minhas) >= MAXIMO_DE_CHAVES_ATIVAS:
            form.add_error(None, _("Você já tem %(n)s chaves ativas. Revogue uma antes.") % {"n": MAXIMO_DE_CHAVES_ATIVAS})
        else:
            chave, texto = servicos.criar_chave(
                organizacao,
                request.user,
                form.cleaned_data["nome"],
                somente_leitura=form.cleaned_data["somente_leitura"],
                validade_em_dias=form.cleaned_data["validade"] or None,
            )
            # the key is shown on this answer only: it is not stored, so there is no page to come back to
            return render(
                request,
                "api/chave_criada.html",
                {"chave": chave, "texto": texto, "endereco": _endereco(request, organizacao)},
            )
    outras = None
    if membro.e_admin:
        outras = ChaveDeApi.objects.filter(organizacao=organizacao).exclude(usuario=request.user).select_related("usuario")
    return render(
        request,
        "api/chaves.html",
        {
            "form": form,
            "minhas": minhas,
            "outras": outras,
            "endereco": _endereco(request, organizacao),
            "documentacao": DOCUMENTACAO,
        },
    )


def _endereco(request, organizacao):
    return request.build_absolute_uri(reverse("api:inicio", args=[organizacao.slug]))


@require_POST
@com_organizacao(modulo="api")
def revogar(request, organizacao, membro, pk):
    """Revokes a key: one's own (even after losing the permission to use the API), or anyone's for admins."""
    chave = get_object_or_404(ChaveDeApi.objects.select_related("usuario"), pk=pk, organizacao=organizacao)
    if chave.usuario_id != request.user.pk and not membro.e_admin:
        raise Http404
    if servicos.revogar_chave(chave, request.user):
        messages.success(request, _("Chave “%(nome)s” revogada. Ela não funciona mais.") % {"nome": chave.nome})
    if membro.pode("api.usar"):
        return redirect("api:chaves", slug=organizacao.slug)
    return redirect("trabalho:painel", slug=organizacao.slug)
