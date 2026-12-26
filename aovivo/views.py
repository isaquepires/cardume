import re

from django.http import Http404, JsonResponse
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from organizacoes.acesso import com_organizacao
from trabalho.models import Card, Fluxo

from .models import CardMudou, FluxoMudou

ASSUNTO = re.compile(r"^(fluxo|card)-(\d{1,18})$")


@require_safe
@never_cache
@com_organizacao(modulo="aovivo")
def mudou(request, organizacao, membro):
    """Whether what a page shows (`assunto`: `fluxo-12`, `card-34`) changed since the `versao` it has or, the first
    time it asks, since `desde`, shortly before it was drawn. Each open page asks this every few seconds."""
    partes = ASSUNTO.match(request.GET.get("assunto", ""))
    if partes is None:
        raise Http404
    tipo, pk = partes[1], int(partes[2])
    if tipo == "fluxo":
        visivel, notas = Fluxo.objects.visiveis_para(membro), FluxoMudou.objects.filter(fluxo=pk)
    else:
        visivel, notas = Card.objects.visiveis_para(membro), CardMudou.objects.filter(card=pk)
    if not visivel.filter(pk=pk).exists():
        raise Http404
    em = notas.values_list("em", flat=True).first()
    versao = em.isoformat() if em else ""
    if "versao" in request.GET:
        mudou = request.GET["versao"] != versao
    else:
        desde = _momento(request.GET.get("desde", ""))
        mudou = em is not None and (desde is None or em > desde)
    return JsonResponse({"mudou": mudou, "versao": versao})


def _momento(texto):
    try:
        momento = parse_datetime(texto)
    except ValueError:
        return None
    return momento if momento is not None and momento.tzinfo is not None else None
