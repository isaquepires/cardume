"""What the contacts read in the portal: each card as they see it, and what happened to them, from the conversations
and the cards' timelines. Of the timeline, only the moves of the flow whose stage shows and the changes of status get
here, and only the ones since the card was published."""

from dataclasses import dataclass
from datetime import datetime

from django.utils.translation import gettext_lazy as _

from trabalho.models import Card, Evento, Vinculo

from .models import Publicacao, Recado

# the client's words for each status
SITUACOES = {
    Card.Status.ATIVO: _("Em andamento"),
    Card.Status.AGUARDANDO: _("Aguardando"),
    Card.Status.FINALIZADO: _("Concluído"),
    Card.Status.CANCELADO: _("Cancelado"),
}
# how far back the timelines are read for the list of news
EVENTOS_LIDOS = 300


@dataclass
class Novidade:
    """`tipo`: "recado", "etapa", "situacao" or "publicado"; `texto` is the stage or the status."""

    tipo: str
    quando: datetime
    assunto: "Assunto"
    texto: str = ""
    recado: Recado | None = None


class Assunto:
    """A card as the portal shows it."""

    def __init__(self, publicacao, etapa=""):
        self.publicacao, self.card = publicacao, publicacao.card
        self.numero, self.titulo, self.texto = self.card.numero, publicacao.titulo, publicacao.texto
        self.etapa = etapa if self.em_andamento else ""

    @property
    def em_andamento(self):
        return self.card.aberto

    @property
    def situacao(self):
        return SITUACOES[self.card.status]

    @property
    def prazo(self):
        return self.card.prazo if self.publicacao.mostrar_prazo and self.em_andamento else None


def assuntos_do_contato(contato):
    """Everything the contact sees, those with the latest changes first."""
    return montar(Publicacao.objects.do_contato(contato).select_related("card", "fluxo").order_by("-card__atualizado_em", "-pk"))


def montar(publicacoes):
    publicacoes = list(publicacoes)
    etapas = {
        (vinculo.card_id, vinculo.fluxo_id): vinculo.coluna.nome
        for vinculo in Vinculo.objects.filter(
            card__in=[publicacao.card_id for publicacao in publicacoes if publicacao.fluxo_id]
        ).select_related("coluna")
    }
    return [
        Assunto(publicacao, etapas.get((publicacao.card_id, publicacao.fluxo_id), "")) for publicacao in publicacoes
    ]


def listar(assuntos, limite=None):
    """What happened to these cards, as far as the client may know, the latest first."""
    por_card = {assunto.card.pk: assunto for assunto in assuntos}
    if not por_card:
        return []
    recados = (
        Recado.objects.filter(card__in=por_card)
        .select_related("autor", "contato")
        .prefetch_related("arquivos")
        .order_by("-criado_em", "-pk")
    )
    lista = [
        Novidade("recado", recado.criado_em, por_card[recado.card_id], recado=recado)
        for recado in (recados[:limite] if limite else recados)
    ]
    desde = min(assunto.publicacao.publicada_em for assunto in assuntos)
    eventos = (
        Evento.objects.filter(card__in=por_card, tipo__in=[Evento.Tipo.MOVIDO, Evento.Tipo.STATUS], quando__gt=desde)
        .select_related("para_coluna")
        .order_by("-quando", "-pk")[:EVENTOS_LIDOS]
    )
    for evento in eventos:
        assunto = por_card[evento.card_id]
        if evento.quando <= assunto.publicacao.publicada_em:
            continue
        if evento.tipo == Evento.Tipo.STATUS:
            situacao = SITUACOES.get(evento.dados.get("para"))
            if situacao:
                lista.append(Novidade("situacao", evento.quando, assunto, texto=situacao))
        elif evento.para_coluna is not None and evento.fluxo_id and evento.fluxo_id == assunto.publicacao.fluxo_id:
            lista.append(Novidade("etapa", evento.quando, assunto, texto=evento.para_coluna.nome))
    # a request made by the client did not "appear": it starts with their own message
    lista += [
        Novidade("publicado", assunto.publicacao.publicada_em, assunto)
        for assunto in assuntos
        if assunto.publicacao.publicada_por_id
    ]
    lista.sort(key=lambda novidade: novidade.quando, reverse=True)
    return lista[:limite] if limite else lista
