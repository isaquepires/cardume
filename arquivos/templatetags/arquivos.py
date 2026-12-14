from django import template

register = template.Library()


@register.simple_tag
def arquivos_do_card(card):
    return list(card.arquivos.select_related("enviado_por"))
