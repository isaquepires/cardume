from django import template

from trabalho import cores

from .. import regras

register = template.Library()


@register.simple_tag
def resumo_dos_sinais(fluxo):
    return regras.resumo(regras.configuracoes({fluxo.pk})[fluxo.pk])


@register.simple_tag
def sinais_do_card(organizacao, vinculos):
    """The card's color signals in the flows the member sees, each one once, with the flows it shows in when it does
    not show in all of them (a column's time is about one flow; the due date, about the card)."""
    vinculos = cores.pintar(organizacao, vinculos)
    vistos = {}
    for vinculo in vinculos:
        for sinal in [*filter(None, [vinculo.sinal_do_prazo]), *vinculo.sinais_de_cor]:
            vistos.setdefault((sinal.cor, sinal.texto), (sinal, []))[1].append(vinculo.fluxo.nome)
    return [(sinal, fluxos if len(fluxos) < len(vinculos) else []) for sinal, fluxos in vistos.values()]
