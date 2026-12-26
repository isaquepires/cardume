"""The page where an admin connects the company's directory."""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from organizacoes.acesso import com_organizacao
from sso.models import Dominio

from . import servicos
from .esquemas import DOCUMENTACAO
from .forms import OpcoesForm

MAXIMO_DE_NOMES = 20


def _diretorio(organizacao):
    diretorio = servicos.do(organizacao)
    if diretorio is None:
        raise Http404
    return diretorio


def _pagina(request, organizacao, form=None):
    diretorio = servicos.do(organizacao)
    contexto = {
        "diretorio": diretorio,
        "dominios": sorted(Dominio.confirmados(organizacao.pk)),
        "endereco": request.build_absolute_uri(reverse("diretorio:scim", args=[organizacao.slug])),
        "documentacao": DOCUMENTACAO,
    }
    if diretorio is not None:
        form = form or OpcoesForm(diretorio=diretorio)
        totais = dict(diretorio.grupos.annotate(total=Count("pessoas")).values_list("pk", "total"))
        membros = organizacao.membros.values("usuario")
        ligadas = diretorio.pessoas.values("usuario")
        fora = servicos.usuarios(diretorio).exclude(pk__in=ligadas)
        contexto |= {
            "form": form,
            "grupos": [(grupo, campo, totais.get(grupo.pk, 0)) for grupo, campo in form.campos_dos_grupos()],
            "ativas": diretorio.pessoas.filter(usuario__in=membros).count(),
            "desativadas": diretorio.pessoas.exclude(usuario__in=membros).count(),
            "total_fora": fora.count(),
            "fora": fora.order_by("nome", "email")[:MAXIMO_DE_NOMES],
        }
    return render(request, "diretorio/configurar.html", contexto)


@require_GET
@com_organizacao(modulo="diretorio", admin=True)
def configurar(request, organizacao, membro):
    return _pagina(request, organizacao)


@require_POST
@never_cache
@com_organizacao(modulo="diretorio", admin=True)
def gerar_chave(request, organizacao, membro):
    try:
        _novo, texto = servicos.gerar_chave(organizacao, request.user)
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
        return redirect("diretorio:configurar", slug=organizacao.slug)
    # shown on this answer only: the key is not stored, so there is no page to come back to
    endereco = request.build_absolute_uri(reverse("diretorio:scim", args=[organizacao.slug]))
    return render(
        request, "diretorio/chave.html", {"texto": texto, "endereco": endereco, "documentacao": DOCUMENTACAO}
    )


@require_POST
@com_organizacao(modulo="diretorio", admin=True)
def salvar_opcoes(request, organizacao, membro):
    diretorio = _diretorio(organizacao)
    form = OpcoesForm(request.POST, diretorio=diretorio)
    if not form.is_valid():
        return _pagina(request, organizacao, form)
    with transaction.atomic():
        servicos.mudar_acesso(diretorio, form.cleaned_data["acesso"], request.user)
        for grupo, acesso in form.acessos_dos_grupos():
            servicos.mudar_acesso_do_grupo(grupo, acesso, request.user)
    messages.success(request, _("Perfis salvos."))
    return redirect("diretorio:configurar", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="diretorio", admin=True)
def desligar(request, organizacao, membro):
    servicos.desligar(_diretorio(organizacao), request.user)
    messages.success(request, _("Diretório desligado. As pessoas continuam na organização, com o perfil que têm."))
    return redirect("diretorio:configurar", slug=organizacao.slug)
