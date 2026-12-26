from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.http import require_POST

from organizacoes.acesso import com_organizacao
from trabalho.models import Fluxo

from . import plano, servicos
from .forms import ArquivoForm, ler_escolhas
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
    importacoes = list(_minhas(membro).defer("tabela", "escolhas")[:30])
    visiveis = set(
        Fluxo.objects.visiveis_para(membro).filter(pk__in={i.fluxo_id for i in importacoes}).values_list("pk", flat=True)
    )
    for importacao in importacoes:
        importacao.mostrar_fluxo = importacao.fluxo_id in visiveis
    return render(request, "importacao/inicio.html", {"form": form, "importacoes": importacoes})


@com_organizacao(modulo="importacao", permissao="importacao.importar")
def importacao(request, organizacao, membro, pk):
    """The import's page: while it is a draft, the check of what will be created; then, what was."""
    objeto = get_object_or_404(_minhas(membro), pk=pk)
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
    get_object_or_404(_minhas(membro), pk=pk, situacao=Situacao.RASCUNHO).delete()
    messages.success(request, _("Arquivo descartado. Nada foi importado."))
    return redirect("importacao:inicio", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="importacao", permissao="importacao.importar")
def desfazer(request, organizacao, membro, pk):
    objeto = get_object_or_404(_minhas(membro).exclude(situacao=Situacao.RASCUNHO), pk=pk)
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
