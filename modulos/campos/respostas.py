"""Custom fields as places for the answers of a form, for the modules that have fields (see `modulos.respostas`)."""

from modulos.importacao import Leitor, NaoEntendido
from modulos.respostas import DestinoDaResposta

from .leitura import ler
from .modelos import Tipo

# the types of question each type of field takes; whoever answers does not know the organization's people
PERGUNTAS = {
    Tipo.TEXTO: ("texto", "email", "telefone", "lista"),
    Tipo.PARAGRAFO: ("texto", "paragrafo", "email", "telefone", "lista"),
    Tipo.NUMERO: ("numero",),
    Tipo.DATA: ("data",),
    Tipo.LISTA: ("lista",),
    Tipo.VARIAS: ("lista",),
    Tipo.SIM_NAO: ("sim_nao",),
    Tipo.LINK: ("texto",),
}


def destinos(campos, prefixo):
    """The fields a question can fill in."""
    return [
        DestinoDaResposta(
            f"{prefixo}.{campo.pk}",
            campo.nome,
            PERGUNTAS[campo.tipo],
            tuple(opcao.nome for opcao in campo.opcoes.all()) if campo.tem_opcoes else None,
            f"{prefixo}:{campo.nome}",
        )
        for campo in campos
        if campo.tipo in PERGUNTAS
    ]


def valores(campos, prefixo, respostas):
    """The answers, {code: value}, as {field: value}. One that does not fit its field is left out: it is in the card's
    description anyway."""
    lidos = {}
    for campo in campos:
        resposta = respostas.get(f"{prefixo}.{campo.pk}")
        if resposta is None or campo.tipo not in PERGUNTAS:
            continue
        if not isinstance(resposta, str):
            lidos[campo] = resposta
            continue
        try:
            lidos[campo] = ler(campo, resposta, Leitor())
        except NaoEntendido:
            pass
    return lidos
