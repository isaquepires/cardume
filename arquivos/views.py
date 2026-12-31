from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import content_disposition_header, url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from modulos.busca import filtro
from organizacoes.acesso import com_organizacao
from trabalho.models import Card

from . import servicos
from .models import Arquivo, Capa


def _voltar(request, organizacao):
    destino = request.POST.get("voltar", "")
    if destino and url_has_allowed_host_and_scheme(destino, {request.get_host()}):
        return redirect(destino)
    return redirect("arquivos:lista", slug=organizacao.slug)


def _arquivo_visivel(organizacao, membro, pk):
    """A file the member may open: the organization's own (with "arquivos.ver") or one of a card they see."""
    arquivo = get_object_or_404(Arquivo.objects.select_related("card", "enviado_por"), organizacao=organizacao, pk=pk)
    if arquivo.card_id is None:
        if not membro.pode("arquivos.ver"):
            raise PermissionDenied
    elif not Card.objects.visiveis_para(membro).filter(pk=arquivo.card_id).exists():
        raise PermissionDenied
    return arquivo


@com_organizacao(modulo="arquivos", permissao="arquivos.ver")
def lista(request, organizacao, membro):
    """The organization's own files, and how much of its quota is used."""
    busca = request.GET.get("q", "").strip()
    arquivos = Arquivo.objects.filter(organizacao=organizacao, card__isnull=True).select_related("enviado_por")
    if busca:
        arquivos = arquivos.filter(filtro(busca, "nome"))
    usado, cota = servicos.usado(organizacao), servicos.cota(organizacao)
    return render(
        request,
        "arquivos/lista.html",
        {"arquivos": arquivos, "busca": busca, "usado": usado, "cota": cota, "por_cento": min(100, round(usado * 100 / cota)) if cota else 100},
    )


@require_POST
@com_organizacao(modulo="arquivos", permissao="arquivos.enviar")
def enviar(request, organizacao, membro):
    """Sends files to the organization, or to a card (`card`, its number) whoever may edit the card."""
    card = None
    if request.POST.get("card"):
        if not membro.pode("cards.editar"):
            raise PermissionDenied
        card = get_object_or_404(Card.objects.visiveis_para(membro), numero=request.POST["card"])
    envios = request.FILES.getlist("arquivos")
    if not envios:
        messages.error(request, _("Escolha um arquivo para enviar."))
    for envio in envios:
        try:
            servicos.enviar(organizacao, envio, request.user, card=card)
        except ValidationError as erro:
            messages.error(request, " ".join(erro.messages))
        else:
            messages.success(request, _("%(nome)s enviado.") % {"nome": envio.name})
    return _voltar(request, organizacao)


@com_organizacao(modulo="arquivos")
def baixar(request, organizacao, membro, pk):
    return servir(_arquivo_visivel(organizacao, membro, pk))


def servir(arquivo):
    """The file, always as a download: an HTML or SVG file opened in the browser could run scripts on this site."""
    resposta = HttpResponse(bytes(arquivo.conteudo.dados), content_type="application/octet-stream")
    resposta["Content-Disposition"] = content_disposition_header(True, arquivo.nome)
    resposta["X-Content-Type-Options"] = "nosniff"
    resposta["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return resposta


@com_organizacao(modulo="arquivos")
def capa(request, organizacao, membro, pk):
    """The small copy of the picture, for the card's face. It never changes: another picture has another address."""
    imagem = get_object_or_404(Capa, arquivo=_arquivo_visivel(organizacao, membro, pk)).imagem
    resposta = HttpResponse(bytes(imagem), content_type="image/webp")
    resposta["X-Content-Type-Options"] = "nosniff"
    resposta["Cache-Control"] = "private, max-age=604800, immutable"
    return resposta


@require_POST
@com_organizacao(modulo="arquivos", permissao="cards.editar")
def usar_na_capa(request, organizacao, membro, pk):
    """Puts the picture on its card's face, or takes it off (`tirar`)."""
    arquivo = _arquivo_visivel(organizacao, membro, pk)
    if request.POST.get("tirar"):
        servicos.tirar_da_capa(arquivo, request.user)
        messages.success(request, _("O card ficou sem imagem de capa."))
        return _voltar(request, organizacao)
    try:
        servicos.usar_na_capa(arquivo, request.user)
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    else:
        messages.success(request, _("%(nome)s está na capa do card.") % {"nome": arquivo.nome})
    return _voltar(request, organizacao)


@require_POST
@com_organizacao(modulo="arquivos")
def apagar(request, organizacao, membro, pk):
    """Whoever sent a file may delete it (with "arquivos.enviar"); others, with "arquivos.gerenciar"."""
    arquivo = _arquivo_visivel(organizacao, membro, pk)
    proprio = arquivo.enviado_por_id == request.user.pk and membro.pode("arquivos.enviar")
    if not (proprio or membro.pode("arquivos.gerenciar")):
        raise PermissionDenied
    servicos.apagar(arquivo, request.user)
    messages.success(request, _("%(nome)s apagado.") % {"nome": arquivo.nome})
    return _voltar(request, organizacao)
