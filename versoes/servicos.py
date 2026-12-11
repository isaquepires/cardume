"""Keeping each text of a card's description, comparing them and bringing one back."""

import difflib
import re

from django.db import transaction
from django.utils.html import escape
from django.utils.safestring import mark_safe

from modulos import ligado
from trabalho import servicos as trabalho

from .models import Versao


def card_editado(sender, card, campos, antes, autor, **kwargs):
    """Receives the core's signal, after the edit is committed: a new description becomes a version."""
    if "descricao" not in campos or not ligado(card.organizacao, "versoes"):
        return
    with transaction.atomic():
        if antes.get("descricao") and not Versao.objects.filter(card=card).exists():
            Versao.objects.create(card=card, texto=antes["descricao"], original=True)
        Versao.objects.create(card=card, texto=card.descricao, autor=autor)


def restaurar(versao, autor):
    """Makes the version's text the card's description again, which saves it as a new version."""
    return trabalho.editar_card(versao.card, autor, descricao=versao.texto)


def comparar(antes, depois):
    """The new text as HTML, with the words taken out in <del> and the ones put in in <ins>."""
    palavras_antes, palavras_depois = re.split(r"(\s+)", antes), re.split(r"(\s+)", depois)
    partes = []
    combinador = difflib.SequenceMatcher(None, palavras_antes, palavras_depois, autojunk=False)
    for operacao, i1, i2, j1, j2 in combinador.get_opcodes():
        if operacao == "equal":
            partes.append(escape("".join(palavras_antes[i1:i2])))
            continue
        if i2 > i1:
            partes.append(f"<del>{escape(''.join(palavras_antes[i1:i2]))}</del>")
        if j2 > j1:
            partes.append(f"<ins>{escape(''.join(palavras_depois[j1:j2]))}</ins>")
    return mark_safe("".join(partes))


def dados_pessoais(usuario, organizacoes):
    """The description texts the person saved."""
    versoes = Versao.objects.filter(autor=usuario, card__organizacao_id__in=organizacoes).select_related(
        "card__organizacao"
    )
    return [
        {
            "organizacao": versao.card.organizacao.slug,
            "card": versao.card.numero,
            "quando": versao.criada_em.isoformat(),
            "texto": versao.texto,
        }
        for versao in versoes.order_by("criada_em")
    ]
