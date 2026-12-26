from django import template

from aplicativo import servicos

register = template.Library()


@register.simple_tag
def dados_do_aplicativo(organizacao):
    """What the head of the organization's pages says about its app."""
    aplicativo = servicos.aplicativo_de(organizacao)
    return {
        "chave": servicos.chave(organizacao),
        "cor": servicos.cor_do_aplicativo(organizacao),
        "nome": aplicativo.nome_curto or organizacao.nome,
        "icone": servicos.endereco_do_icone(organizacao, 180, aplicativo=aplicativo),
    }
