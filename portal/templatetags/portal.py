from django import template

from .. import servicos
from ..models import Publicacao

register = template.Library()


@register.simple_tag
def portal_do_card(card):
    """What the card's panel shows: whether it is published, for whom, and the last message."""
    publicacao = Publicacao.objects.filter(card=card).first()
    recados = card.recados_do_portal.select_related("autor", "contato")
    ultimo = recados.order_by("criado_em", "pk").last()
    no_ar = publicacao is not None and publicacao.no_ar
    if not no_ar and ultimo is None and not card.contatos.exists():
        return None
    return {
        "no_ar": no_ar,
        "ultimo": ultimo,
        "total": recados.count() if ultimo else 0,
        "esperando": no_ar and ultimo is not None and not ultimo.da_equipe,
        "leitores": [pessoa["contato"] for pessoa in servicos.quem_ve(card) if pessoa["situacao"] == "sim"] if no_ar else [],
    }


@register.simple_tag
def portal_do_contato(contato):
    """The contact's access and how many cards they see in the portal."""
    return {
        "situacao": servicos.situacao_do_acesso(contato),
        "acesso": getattr(contato, "acesso_ao_portal", None),
        "publicados": Publicacao.objects.do_contato(contato).count(),
    }
