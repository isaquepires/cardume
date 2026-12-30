from django import template

from ..imagens import TIPOS

register = template.Library()


@register.simple_tag
def arquivos_do_card(card):
    """The card's files, each with `serve_de_capa`: whether it says it is a picture a card face can show."""
    arquivos = list(card.arquivos.select_related("enviado_por", "capa").defer("capa__imagem"))
    for arquivo in arquivos:
        arquivo.serve_de_capa = arquivo.tipo in TIPOS
    return arquivos
