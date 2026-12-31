from dataclasses import replace

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from modulos import ligado
from organizacoes.acesso import com_organizacao
from organizacoes.marca import marca_da
from organizacoes.models import Membro
from trabalho import planilhas
from trabalho.models import Fluxo

from . import servicos
from .forms import FormularioForm, PerguntasFormSet, RespostaForm
from .lugares import Lugares
from .models import Formulario

PERMISSAO = "formularios.gerenciar"


def _formulario(organizacao, membro, pk):
    """A form of the organization whose flow the member sees."""
    return get_object_or_404(
        Formulario.objects.select_related("coluna__fluxo"),
        organizacao=organizacao,
        coluna__fluxo__in=Fluxo.objects.visiveis_para(membro),
        pk=pk,
    )


@com_organizacao(modulo="formularios", permissao=PERMISSAO)
def lista(request, organizacao, membro):
    formularios = (
        Formulario.objects.filter(organizacao=organizacao, coluna__fluxo__in=Fluxo.objects.visiveis_para(membro))
        .select_related("coluna__fluxo")
    )
    return render(request, "formularios/lista.html", {"formularios": formularios})


@com_organizacao(modulo="formularios", permissao=PERMISSAO)
def formulario(request, organizacao, membro, pk=None):
    """Creates or changes a form and its questions; also lists its latest answers."""
    formulario = _formulario(organizacao, membro, pk) if pk is not None else None
    if request.method == "POST" and formulario is not None and request.POST.get("acao") == "apagar":
        servicos.apagar_formulario(formulario, por=request.user)
        messages.success(request, _("Formulário %(nome)s apagado. Os cards que ele criou continuam.") % {"nome": formulario.nome})
        return redirect("formularios:lista", slug=organizacao.slug)
    instancia = formulario or Formulario(organizacao=organizacao)
    dados = request.POST if request.method == "POST" else None
    form = FormularioForm(dados, instance=instancia, membro=membro)
    # the places for the answers are those of the flow the form points to, or will
    fluxo = instancia.coluna.fluxo if formulario else None
    if dados is not None and form.is_valid():
        fluxo = form.cleaned_data["coluna"].fluxo
    lugares = Lugares(organizacao, fluxo)
    perguntas = PerguntasFormSet(
        dados, instance=instancia, prefix="perguntas", form_kwargs={"lugares": lugares, "membro": membro}
    )
    if dados is not None and form.is_valid() and perguntas.is_valid():
        formulario = servicos.salvar_formulario(form, perguntas, por=request.user)
        messages.success(request, _("Formulário %(nome)s salvo.") % {"nome": formulario.nome})
        return redirect("formularios:formulario", slug=organizacao.slug, pk=formulario.pk)
    respostas = list(formulario.respostas.select_related("card")[:30]) if formulario else []
    visiveis = servicos.cards_visiveis(respostas, membro)
    link = request.build_absolute_uri(formulario_url(organizacao, formulario)) if formulario else ""
    return render(
        request,
        "formularios/formulario.html",
        {
            "formulario": formulario,
            "form": form,
            "perguntas": perguntas,
            "respostas": [(resposta, resposta.card_id in visiveis) for resposta in respostas],
            "link": link,
            "sem_fluxo": fluxo is None,
        },
    )


@com_organizacao(modulo="formularios", permissao=PERMISSAO)
def exportar(request, organizacao, membro, pk, formato):
    """Every answer the form has kept, as a spreadsheet."""
    if formato not in planilhas.FORMATOS:
        raise Http404
    tabela = servicos.tabela_de_respostas(_formulario(organizacao, membro, pk), membro, por=request.user)
    return planilhas.resposta(tabela, formato)


def formulario_url(organizacao, formulario):
    return reverse("formularios:responder", args=[organizacao.slug, formulario.chave])


@require_POST
@com_organizacao(modulo="formularios", permissao=PERMISSAO)
def apagar_resposta(request, organizacao, membro, pk):
    """Deletes a stored answer (for when the person asks); the card it became stays."""
    formulario = _formulario(organizacao, membro, request.POST.get("formulario") or 0)
    formulario.respostas.filter(pk=pk).delete()
    messages.success(request, _("Resposta apagada. O card dela continua."))
    return redirect("formularios:formulario", slug=organizacao.slug, pk=formulario.pk)


def responder(request, slug, chave):
    """The form's own page: public, or only for the organization's members. Not behind `com_organizacao`, since
    anyone with the link may answer a public form."""
    formulario = get_object_or_404(
        Formulario.objects.select_related("organizacao", "coluna__fluxo"), organizacao__slug=slug, chave=chave
    )
    organizacao = formulario.organizacao
    do_dominio = getattr(request, "organizacao_do_dominio", None)
    if not ligado(organizacao, "formularios") or (do_dominio is not None and do_dominio != organizacao):
        raise Http404
    membro = None
    if request.user.is_authenticated:
        membro = Membro.objects.filter(organizacao=organizacao, usuario=request.user).first()
    if not formulario.publico and membro is None:
        if request.user.is_authenticated:
            raise Http404
        return redirect_to_login(request.get_full_path())
    contexto = {
        "formulario": formulario,
        # the organization's name and color, without its menu (the visitor may not be a member) or its logo
        "marca": replace(marca_da(organizacao, organizacao), logo=""),
        "organizacao": None,
    }
    if not formulario.ativo:
        return render(request, "formularios/responder.html", {**contexto, "fechado": True})
    lugares = Lugares(organizacao, formulario.coluna.fluxo)
    form = RespostaForm(request.POST or None, request.FILES or None, formulario=formulario, lugares=lugares)
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["site"]:
            # a robot: it is told the answer went, and nothing is kept
            return render(request, "formularios/responder.html", {**contexto, "enviado": True})
        if not servicos.pode_receber(formulario):
            form.add_error(None, _("Muitas respostas agora. Tente de novo em um minuto."))
        elif membro is None and not servicos.cabem_os_arquivos(formulario, form.arquivos()):
            form.add_error(None, _("Muitos arquivos agora. Tente mais tarde ou envie arquivos menores."))
        else:
            try:
                servicos.receber(
                    formulario, form.respostas(), request.user if membro else None, lugares=lugares, valores=form.para_os_modulos()
                )
            except ValidationError as erro:
                form.add_error(None, erro)
            else:
                return render(request, "formularios/responder.html", {**contexto, "enviado": True})
    return render(request, "formularios/responder.html", {**contexto, "form": form})

