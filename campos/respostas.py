"""The answers to a form as values of the flow's custom fields."""

from modulos.campos import respostas as comum
from modulos.respostas import ReceptorDeRespostas

from . import servicos


class PreencherCampos(ReceptorDeRespostas):
    def destinos(self, organizacao, fluxo):
        return comum.destinos(fluxo.campos.prefetch_related("opcoes"), "campos") if fluxo is not None else []

    def guardar(self, fluxo, card, respostas, autor):
        # the card has just been created, and the form says in its description what was answered
        for campo, valor in comum.valores(fluxo.campos.prefetch_related("opcoes"), "campos", respostas).items():
            servicos.gravar_em_lote(campo, {card: valor})


receptor = PreencherCampos()
