"""The board's queries, which the list and the modules' views of a flow (the Gantt view...) share: the flow links a
member sees, with what a card face shows. The filters they also share are in trabalho/filtros.py."""

from django.db.models import Count, Q

from .models import Card, Coluna, Fluxo, Vinculo, privacidade_das_tarefas

# finished work: the card sits in a done column of the flow, or was closed
FEITO = Q(coluna__tipo=Coluna.Tipo.FINALIZADO) | ~Q(card__status__in=Card.ABERTOS)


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
