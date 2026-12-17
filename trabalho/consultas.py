"""The board's queries, which the list and the modules' views of a flow (the Gantt view...) share: the flow links a
member sees, with what a card face shows, and the board's filters."""

from django.db.models import Count, Q

from .models import Card, Vinculo, privacidade_das_tarefas


def vinculos_do_quadro(fluxo, membro):
    """The flow links the member can see, with what the card face on the board shows."""
    privacidade = privacidade_das_tarefas(membro, "card__tarefas__") or Q()
    return (
        Vinculo.objects.filter(fluxo=fluxo, card__in=Card.objects.visiveis_para(membro))
        .select_related("card", "card__lider", "coluna")
        .prefetch_related("card__tags")
        .annotate(
            total_de_tarefas=Count("card__tarefas", filter=privacidade, distinct=True),
            tarefas_feitas=Count(
                "card__tarefas", filter=privacidade & Q(card__tarefas__concluida_em__isnull=False), distinct=True
            ),
            total_de_fluxos=Count("card__vinculos", distinct=True),
        )
        .order_by("posicao", "id")
    )


def filtrar(request, vinculos):
    """The board's and the list's filters, from the query string: the filtered links, the filters and whether any
    of them narrows the cards."""
    filtros = {
        "q": request.GET.get("q", "").strip(),
        "tag": request.GET.get("tag", ""),
        "lider": request.GET.get("lider", ""),
        "cancelados": request.GET.get("cancelados") == "1",
    }
    if filtros["q"]:
        busca = Q(card__titulo__icontains=filtros["q"])
        if filtros["q"].lstrip("#").isdigit():
            busca |= Q(card__numero=int(filtros["q"].lstrip("#")))
        vinculos = vinculos.filter(busca)
    if filtros["tag"].isdigit():
        vinculos = vinculos.filter(card__tags=int(filtros["tag"]))
    if filtros["lider"] == "eu":
        vinculos = vinculos.filter(card__lider=request.user)
    if not filtros["cancelados"]:
        vinculos = vinculos.exclude(card__status=Card.Status.CANCELADO)
    return vinculos, filtros, bool(filtros["q"] or filtros["tag"] or filtros["lider"])
