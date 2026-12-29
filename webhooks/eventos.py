"""What becomes a delivery: the core's signals, turned into an event's body for each webhook that wants it.

The body is taken when the event happens. Secret cards and private tasks stay out: a webhook is the organization's,
and what goes out to another system should be what the whole team may see."""

import logging
import uuid
from functools import wraps

from django.db import transaction
from django.utils import timezone

from api import dados
from modulos.registro import ligado
from organizacoes.dominios import endereco
from trabalho.models import Card
from trabalho.servicos import automacao_atual

from .models import Entrega, Evento, Webhook

logger = logging.getLogger(__name__)


def _seguro(receptor):
    # a webhook problem must never break the page that changed the card: the change is already saved
    @wraps(receptor)
    def envolvido(sender, **kwargs):
        try:
            receptor(**kwargs)
        except Exception:
            logger.exception("Could not queue the webhook deliveries of %s", receptor.__name__)

    return envolvido


def interessados(organizacao, evento, fluxos):
    """The organization's webhooks that want the event, for a card in these flows (ids)."""
    if not ligado(organizacao, "webhooks"):
        return []
    return [
        webhook
        for webhook in Webhook.objects.filter(organizacao=organizacao, ativo=True)
        if evento in webhook.eventos and (not webhook.fluxo_nome or webhook.fluxo_id in fluxos)
    ]


def corpo(organizacao, evento, autor, conteudo):
    return {
        "id": str(uuid.uuid4()),
        "evento": evento,
        "quando": timezone.now(),
        "organizacao": {"slug": organizacao.slug, "nome": organizacao.nome},
        "autor": dados.pessoa(autor),
        "automacao": automacao_atual(),
        "dados": conteudo,
    }


def enfileirar(organizacao, evento, autor, fluxos, montar):
    """Queues a delivery for each webhook that wants the event. `montar` builds the event's data only if one does."""
    webhooks = interessados(organizacao, evento, fluxos)
    if not webhooks:
        return []
    conteudo = corpo(organizacao, evento, autor, montar())
    agora = timezone.now()
    return Entrega.objects.bulk_create(
        Entrega(webhook=webhook, evento=evento, corpo=conteudo, proxima_tentativa_em=agora) for webhook in webhooks
    )


def _card(card):
    card = dados.com_relacoes(Card.objects).get(pk=card.pk)
    return dados.card(
        card,
        lambda caminho: endereco(card.organizacao, caminho),
        {vinculo.fluxo_id for vinculo in card.vinculos.all()},
    )


def _fluxos(card):
    return set(card.vinculos.values_list("fluxo_id", flat=True))


def _coluna(coluna):
    return {"id": coluna.pk, "nome": coluna.nome} if coluna is not None else None


def _do_card(evento, card, autor, fluxos=None, **mais):
    if card.secreto:
        return
    enfileirar(
        card.organizacao,
        evento,
        autor,
        _fluxos(card) if fluxos is None else fluxos,
        lambda: {"card": _card(card), **{chave: valor() if callable(valor) else valor for chave, valor in mais.items()}},
    )


@_seguro
def card_criado(card, autor, **kwargs):
    _do_card(Evento.CARD_CRIADO, card, autor)


@_seguro
def card_editado(card, campos, autor, **kwargs):
    _do_card(Evento.CARD_EDITADO, card, autor, campos=list(campos))


@_seguro
def card_entrou_na_coluna(card, vinculo, de_coluna, autor, **kwargs):
    _do_card(
        Evento.CARD_MOVIDO,
        card,
        autor,
        fluxos={vinculo.fluxo_id},
        fluxo=lambda: {"id": vinculo.fluxo_id, "nome": vinculo.fluxo.nome},
        de_coluna=lambda: _coluna(de_coluna),
        para_coluna=lambda: _coluna(vinculo.coluna),
    )


@_seguro
def card_saiu_do_fluxo(card, fluxo, de_coluna, autor, **kwargs):
    _do_card(
        Evento.CARD_SAIU_DO_FLUXO,
        card,
        autor,
        fluxos={fluxo.pk},
        fluxo=lambda: {"id": fluxo.pk, "nome": fluxo.nome},
        de_coluna=lambda: _coluna(de_coluna),
    )


@_seguro
def status_alterado(card, de, para, autor, **kwargs):
    _do_card(Evento.CARD_STATUS, card, autor, de=de, para=para)


@_seguro
def card_comentado(card, comentario, autor, **kwargs):
    _do_card(Evento.CARD_COMENTADO, card, autor, comentario=lambda: dados.comentario(comentario))


@_seguro
def card_sera_apagado(card, autor, **kwargs):
    # still inside the deletion's transaction: a savepoint, so a failure here does not undo it
    with transaction.atomic():
        _do_card(Evento.CARD_APAGADO, card, autor)


def _da_tarefa(evento, tarefa, autor, **mais):
    card = tarefa.card
    if tarefa.privada or (card is not None and card.secreto):
        return
    enfileirar(
        tarefa.organizacao,
        evento,
        autor,
        _fluxos(card) if card is not None else set(),
        lambda: {"tarefa": dados.tarefa(tarefa), "card": _card(card) if card is not None else None, **mais},
    )


@_seguro
def tarefa_criada(tarefa, autor, **kwargs):
    _da_tarefa(Evento.TAREFA_CRIADA, tarefa, autor)


@_seguro
def tarefa_concluida(tarefa, autor, **kwargs):
    _da_tarefa(Evento.TAREFA_CONCLUIDA, tarefa, autor)


@_seguro
def tarefa_editada(tarefa, campos, autor, **kwargs):
    _da_tarefa(Evento.TAREFA_EDITADA, tarefa, autor, campos=list(campos))


@_seguro
def tarefa_apagada(tarefa, autor, **kwargs):
    _da_tarefa(Evento.TAREFA_APAGADA, tarefa, autor)


RECEPTORES = {
    "card_criado": card_criado,
    "card_editado": card_editado,
    "card_entrou_na_coluna": card_entrou_na_coluna,
    "card_saiu_do_fluxo": card_saiu_do_fluxo,
    "status_alterado": status_alterado,
    "card_comentado": card_comentado,
    "card_sera_apagado": card_sera_apagado,
    "tarefa_criada": tarefa_criada,
    "tarefa_concluida": tarefa_concluida,
    "tarefa_editada": tarefa_editada,
    "tarefa_apagada": tarefa_apagada,
}
