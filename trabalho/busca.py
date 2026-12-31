"""What the organization's search finds in the core: flows, cards and tasks, only the ones the person sees."""

import re

from django.db.models import Case, F, Prefetch, Q, Value, When
from django.urls import reverse
from django.utils.translation import gettext as _

from modulos.busca import Achado, filtro, grupo, trecho

from .models import Card, Fluxo, Tarefa, Vinculo

_SO_NUMERO = re.compile(r"#?(\d{1,9})$")


def numero(texto):
    """The card number someone typed, with or without the #, or None."""
    achado = _SO_NUMERO.match(texto.strip())
    return int(achado[1]) if achado else None


def filtro_de_cards(texto, *campos, card=""):
    """The condition for a card to match: its number, or every word in one of the fields. `card` is the path to the
    card ("card__" from a flow link)."""
    condicao = filtro(texto, *(card + campo for campo in campos))
    n = numero(texto)
    return condicao | Q(**{f"{card}numero": n}) if n is not None else condicao


def com_vinculos_visiveis(membro):
    """The cards' flow links the member may know of: no private flow's name leaks."""
    vinculos = Vinculo.objects.filter(fluxo__in=Fluxo.objects.visiveis_para(membro)).select_related("fluxo", "coluna")
    return Prefetch("vinculos", queryset=vinculos)


def _primeiro(condicao):
    return Case(When(condicao, then=Value(0)), default=Value(1))


def buscar(membro, texto, limite):
    slug = membro.organizacao.slug

    fluxos = Fluxo.objects.visiveis_para(membro).filter(filtro(texto, "nome", "descricao"))
    yield grupo(
        "fluxos", _("Fluxos"), fluxos.order_by("arquivado", _primeiro(filtro(texto, "nome")), "nome"), limite,
        lambda fluxo: Achado(
            fluxo.nome,
            reverse("trabalho:quadro", args=[slug, fluxo.pk]),
            selo=_("Arquivado") if fluxo.arquivado else "",
            trecho="" if trecho(fluxo.nome, texto) else trecho(fluxo.descricao, texto),
        ),
    )

    com_a_tag = Card.tags.through.objects.filter(filtro(texto, "tag__nome")).values("card_id")
    cards = (
        Card.objects.visiveis_para(membro)
        .filter(filtro_de_cards(texto, "titulo", "descricao") | Q(pk__in=com_a_tag))
        .prefetch_related(com_vinculos_visiveis(membro))
        .annotate(
            pelo_titulo=_primeiro(filtro_de_cards(texto, "titulo")),
            em_aberto=_primeiro(Q(status__in=Card.ABERTOS)),
        )
        .order_by("pelo_titulo", "em_aberto", "-atualizado_em")
    )
    yield grupo(
        "cards", _("Cards"), cards, limite,
        lambda card: Achado(
            f"#{card.numero} {card.titulo}",
            reverse("trabalho:card", args=[slug, card.numero]),
            selo="" if card.status == Card.Status.ATIVO else card.get_status_display(),
            onde="; ".join(f"{vinculo.fluxo.nome}: {vinculo.coluna.nome}" for vinculo in card.vinculos.all()),
            trecho="" if trecho(card.titulo, texto) else trecho(card.descricao, texto),
        ),
    )

    tarefas = (
        Tarefa.objects.visiveis_para(membro)
        .filter(filtro(texto, "titulo", "descricao"))
        .select_related("card")
        .annotate(pelo_titulo=_primeiro(filtro(texto, "titulo")), aberta=_primeiro(Q(concluida_em__isnull=True)))
        .order_by("pelo_titulo", "aberta", F("prazo").asc(nulls_last=True), "-pk")
    )
    yield grupo(
        "tarefas", _("Tarefas"), tarefas, limite,
        lambda tarefa: Achado(
            tarefa.titulo,
            reverse("trabalho:tarefa", args=[slug, tarefa.pk]),
            selo=_("Concluída") if tarefa.concluida_em else "",
            onde=f"#{tarefa.card.numero} {tarefa.card.titulo}" if tarefa.card else "",
            url_de_onde=reverse("trabalho:card", args=[slug, tarefa.card.numero]) if tarefa.card else "",
            trecho="" if trecho(tarefa.titulo, texto) else trecho(tarefa.descricao, texto),
        ),
    )
