"""The board's queries, which the list and the modules' views of a flow (the Gantt view...) share: the flow links a
member sees, with what a card face shows, and the board's filters."""

from django.db.models import Count, Q

from .models import Card, Coluna, Fluxo, Vinculo, privacidade_das_tarefas

# finished work: the card sits in a done column of the flow, or was closed
FEITO = Q(coluna__tipo=Coluna.Tipo.FINALIZADO) | ~Q(card__status=Card.Status.ATIVO)


def vinculos_visiveis(fluxo, membro):
    """The flow links the member can see, in the board's order. Only the links: a flow piles up thousands of cards over
    the years, so a page finds out here which ones it shows and then asks `carregar` for those."""
    return Vinculo.objects.filter(fluxo=fluxo, card__in=Card.objects.visiveis_para(membro)).order_by("posicao", "id")


def vinculos_do_quadro(fluxo, membro):
    """The flow links the member can see, with what the card face on the board shows."""
    return _com_a_capa(vinculos_visiveis(fluxo, membro), membro)


def carregar(chaves, membro):
    """The links with these ids, already known to be visible to the member, in the same order and with what the card face
    shows."""
    achados = _com_a_capa(Vinculo.objects.all(), membro).in_bulk(chaves)
    return [achados[chave] for chave in chaves if chave in achados]


def _com_a_capa(vinculos, membro):
    privacidade = privacidade_das_tarefas(membro, "card__tarefas__") or Q()
    return (
        vinculos.select_related("card", "card__lider", "coluna")
        .prefetch_related("card__tags", "card__equipe")
        .annotate(
            total_de_tarefas=Count("card__tarefas", filter=privacidade, distinct=True),
            tarefas_feitas=Count(
                "card__tarefas", filter=privacidade & Q(card__tarefas__concluida_em__isnull=False), distinct=True
            ),
            total_de_fluxos=Count("card__vinculos", distinct=True),
        )
    )


def colunas_a_mao(fluxo):
    """The flow's columns where people may put cards, in order."""
    return [coluna for coluna in fluxo.colunas.all() if not coluna.sem_entrada_a_mao]


def colunas_do_card(membro, card):
    """The columns the card is in, of the flows in use the member sees: where a copy of it goes. For one that takes no
    cards by hand, the flow's first that does."""
    fluxos = Fluxo.objects.visiveis_para(membro).filter(arquivado=False)
    colunas = []
    for vinculo in card.vinculos.filter(fluxo__in=fluxos).select_related("coluna__fluxo").order_by("pk"):
        abertas = [vinculo.coluna] if not vinculo.coluna.sem_entrada_a_mao else colunas_a_mao(vinculo.fluxo)
        colunas.extend(abertas[:1])
    return colunas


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
