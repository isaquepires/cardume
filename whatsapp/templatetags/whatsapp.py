from django import template
from django.db.models import Count, Q

from trabalho.models import Card

from .. import telefones
from ..models import Conta, Conversa, Mensagem

register = template.Library()


@register.simple_tag
def whatsapp_do_card(card):
    """What the card's panel shows: the last message and how many there are, or whether there is someone to write to.
    None when there is nothing to show."""
    mensagens = card.mensagens_do_whatsapp
    ultima = mensagens.select_related("contato", "enviada_por").order_by("enviada_em", "pk").last()
    conectado = Conta.objects.filter(organizacao=card.organizacao_id).exists()
    if ultima is None and not (conectado and card.contatos.exclude(telefone="").exists()):
        return None
    esperando = Conversa.objects.filter(card=card, esperando_resposta=True).exists()
    return {"ultima": ultima, "total": mensagens.count() if ultima else 0, "conectado": conectado, "esperando": esperando}


@register.simple_tag
def whatsapp_do_contato(contato, membro):
    """The contact's latest messages, on the cards the person sees."""
    return list(
        Mensagem.objects.filter(contato=contato, card__in=Card.objects.visiveis_para(membro))
        .select_related("card", "enviada_por")
        .order_by("-enviada_em", "-pk")[:10]
    )


@register.simple_tag
def whatsapp_do_atendimento(organizacao, membro):
    """The inbox's conversations, those waiting for an answer first, on the cards the person sees."""
    conta = Conta.objects.filter(organizacao=organizacao).first()
    if conta is None:
        return None
    conversas = (
        conta.conversas.filter(card__in=Card.objects.visiveis_para(membro), ultima_em__isnull=False)
        .select_related("contato", "card")
        .annotate(recebidas=Count("mensagens", filter=Q(mensagens__direcao=Mensagem.Direcao.RECEBIDA)))
        .order_by("-esperando_resposta", "-ultima_em", "-pk")[:30]
    )
    return {"conta": conta, "conversas": list(conversas)}


@register.filter
def telefone_legivel(numero):
    return telefones.legivel(numero) if numero else ""
