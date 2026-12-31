from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.http import require_POST

from modulos.registro import importadores
from organizacoes.acesso import com_organizacao
from trabalho.models import Fluxo

from . import outros, plano, servicos
from .forms import ArquivoDeOutroForm, ArquivoForm, ler_escolhas
from .leitura import ArquivoRecusado
from .models import Importacao

Situacao = Importacao.Situacao


def _minhas(membro):
    """The imports the member may see: their own and, for admins, the ones the others finished. A draft is only for
    who brought it: nobody else knows yet what is in the file."""
    importacoes = Importacao.objects.filter(organizacao=membro.organizacao).select_related("fluxo", "criada_por")
    minhas = importacoes.filter(criada_por=membro.usuario)
    return minhas | importacoes.exclude(situacao=Situacao.RASCUNHO) if membro.e_admin else minhas


@com_organizacao(modulo="importacao", permissao="importacao.importar")
def inicio(request, organizacao, membro):
    if not membro.pode("cards.criar"):
        raise PermissionDenied(_("Seu perfil de acesso não permite criar cards."))
    form = ArquivoForm(request.POST or None, request.FILES or None, membro=membro, initial={"fluxo": request.GET.get("fluxo")})
    if request.method == "POST" and form.is_valid():
        dados = form.cleaned_data
        try:
            nova = servicos.comecar(
                dados["arquivo"], membro, fluxo=dados["fluxo"], nome=dados.get("nome", ""), privado=dados.get("privado", False)
            )
        except ArquivoRecusado as erro:
            form.add_error("arquivo", str(erro))
        else:
            return redirect("importacao:importacao", slug=organizacao.slug, pk=nova.pk)
    importacoes = list(_minhas(membro).filter(o_que="").defer("tabela", "escolhas")[:30])
    visiveis = set(
        Fluxo.objects.visiveis_para(membro).filter(pk__in={i.fluxo_id for i in importacoes}).values_list("pk", flat=True)
    )
    for importacao in importacoes:
        importacao.mostrar_fluxo = importacao.fluxo_id in visiveis
    contexto = {"form": form, "importacoes": importacoes, "importadores": importadores(membro)}
    return render(request, "importacao/inicio.html", contexto)


@com_organizacao(modulo="importacao", permissao="importacao.importar")
def inicio_de_outro(request, organizacao, membro, codigo):
    """The file with something of another module (contacts), and the ones brought before."""
    importador = outros.importador(membro, codigo)
    if importador is None:
        raise Http404
    form = ArquivoDeOutroForm(request.POST or None, request.FILES or None, importador=importador)
    if request.method == "POST" and form.is_valid():
        try:
            nova = servicos.comecar_outro(form.cleaned_data["arquivo"], membro, codigo, importador)
        except ArquivoRecusado as erro:
            form.add_error("arquivo", str(erro))
        else:
            return redirect("importacao:importacao", slug=organizacao.slug, pk=nova.pk)
    importacoes = list(_minhas(membro).filter(o_que=codigo).defer("tabela", "escolhas", "criados")[:30])
    for feita in importacoes:
        feita.quantos = importador.contar(feita.total)
    return render(
        request, "importacao/inicio_de_outro.html", {"form": form, "importador": importador, "importacoes": importacoes}
    )


@com_organizacao(modulo="importacao", permissao="importacao.importar")
def importacao(request, organizacao, membro, pk):
    """The import's page: while it is a draft, the check of what will be created; then, what was."""
    objeto = get_object_or_404(_minhas(membro), pk=pk)
    if objeto.o_que:
        return _de_outro(request, membro, objeto)
    if objeto.situacao != Situacao.RASCUNHO:
        return _pronta(request, membro, objeto)
    if objeto.fluxo_id and not Fluxo.objects.visiveis_para(membro).filter(pk=objeto.fluxo_id).exists():
        raise Http404
    if objeto.fluxo_id is None and not objeto.nome_do_fluxo:
        # the flow it was for no longer exists
        objeto.delete()
        messages.error(request, _("O fluxo desta importação foi apagado. Mande o arquivo de novo."))
        return redirect("importacao:inicio", slug=organizacao.slug)

    if request.method == "POST":
        escolhas = ler_escolhas(request.POST, objeto)
        mudou = escolhas != objeto.escolhas
        if mudou:
            objeto.escolhas = escolhas
            objeto.save(update_fields=["escolhas"])
        if request.POST.get("acao") == "importar":
            if mudou:
                messages.warning(request, _("As escolhas mudaram. Confira o resultado e importe de novo."))
            else:
                try:
                    feita = servicos.importar(objeto, membro)
                except ValidationError as erro:
                    for mensagem in erro.messages:
                        messages.error(request, mensagem)
                else:
                    messages.success(
                        request,
                        ngettext("%(n)s card importado.", "%(n)s cards importados.", feita.total) % {"n": feita.total},
                    )
                return redirect("importacao:importacao", slug=organizacao.slug, pk=pk)
        if not request.htmx:
            return redirect("importacao:importacao", slug=organizacao.slug, pk=pk)
    return render(
        request,
        "importacao/conferir.html",
        {"importacao": objeto, "plano": plano.planejar(objeto, membro), "avisos": objeto.tabela["avisos"]},
    )


def _de_outro(request, membro, objeto):
    """The page of an import of something else: the check, or what was created."""
    importador = outros.importador(membro, objeto.o_que)
    if importador is None:
        raise Http404
    contexto = {"importacao": objeto, "importador": importador, "endereco": importador.endereco(membro.organizacao)}
    if objeto.situacao != Situacao.RASCUNHO:
        apagar, ficar = outros.o_que_desfaz(objeto, importador) if objeto.situacao == Situacao.FEITA else (0, 0)
        contexto |= {"quantos": importador.contar(objeto.total), "apagar": apagar, "ficar": ficar}
        contexto["quantos_apaga"] = importador.contar(apagar)
        return render(request, "importacao/pronta_de_outro.html", contexto)

    if request.method == "POST":
        escolhas = outros.ler_escolhas(request.POST, objeto, importador)
        mudou = escolhas != objeto.escolhas
        if mudou:
            objeto.escolhas = escolhas
            objeto.save(update_fields=["escolhas"])
        if request.POST.get("acao") == "importar":
            if mudou:
                messages.warning(request, _("As escolhas mudaram. Confira o resultado e importe de novo."))
            else:
                try:
                    feita = outros.importar(objeto, importador, membro)
                except ValidationError as erro:
                    for mensagem in erro.messages:
                        messages.error(request, mensagem)
                else:
                    messages.success(request, _("Importação feita: %(quantos)s.") % {"quantos": importador.contar(feita.total)})
            return redirect("importacao:importacao", slug=membro.organizacao.slug, pk=objeto.pk)
        if not request.htmx:
            return redirect("importacao:importacao", slug=membro.organizacao.slug, pk=objeto.pk)
    contexto |= {"plano": outros.planejar(objeto, importador, membro), "avisos": objeto.tabela["avisos"]}
    return render(request, "importacao/conferir_outro.html", contexto)


def _pronta(request, membro, objeto):
    ve_o_fluxo = objeto.fluxo_id and Fluxo.objects.visiveis_para(membro).filter(pk=objeto.fluxo_id).exists()
    apagar, ficar = servicos.o_que_desfaz(objeto) if objeto.situacao == Situacao.FEITA else (0, 0)
    return render(
        request,
        "importacao/pronta.html",
        {"importacao": objeto, "ve_o_fluxo": ve_o_fluxo, "apagar": apagar, "ficar": ficar},
    )


@require_POST
@com_organizacao(modulo="importacao", permissao="importacao.importar")
def descartar(request, organizacao, membro, pk):
    objeto = get_object_or_404(_minhas(membro), pk=pk, situacao=Situacao.RASCUNHO)
    objeto.delete()
    messages.success(request, _("Arquivo descartado. Nada foi importado."))
    if objeto.o_que:
        return redirect("importacao:de_outro", slug=organizacao.slug, codigo=objeto.o_que)
    return redirect("importacao:inicio", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="importacao", permissao="importacao.importar")
def desfazer(request, organizacao, membro, pk):
    objeto = get_object_or_404(_minhas(membro).exclude(situacao=Situacao.RASCUNHO), pk=pk)
    if objeto.o_que:
        return _desfazer_outro(request, membro, objeto)
    try:
        apagados, ficam = servicos.desfazer(objeto, request.user)
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    else:
        texto = ngettext("Importação desfeita: %(n)s card apagado.", "Importação desfeita: %(n)s cards apagados.", apagados)
        messages.success(request, texto % {"n": apagados})
        if ficam:
            messages.warning(
                request,
                _("Ficaram os cards que alguém já usou: %(cards)s.")
                % {"cards": ", ".join(f"#{card.numero}" for card in ficam[:20]) + ("…" if len(ficam) > 20 else "")},
            )
    return redirect("importacao:importacao", slug=organizacao.slug, pk=pk)


def _desfazer_outro(request, membro, objeto):
    importador = outros.importador(membro, objeto.o_que)
    if importador is None:
        raise Http404
    try:
        apagados, ficam = outros.desfazer(objeto, importador, request.user)
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    else:
        messages.success(request, _("Importação desfeita. Apagados: %(quantos)s.") % {"quantos": importador.contar(apagados)})
        if ficam:
            messages.warning(
                request, _("Continuam, porque alguém já mudou ou usou: %(quantos)s.") % {"quantos": importador.contar(ficam)}
            )
    return redirect("importacao:importacao", slug=membro.organizacao.slug, pk=objeto.pk)
