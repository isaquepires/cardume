"""Where the answers of a form go, besides the card's description: what the modules that are on do with them."""

from modulos.registro import receptores_de_respostas
from modulos.respostas import ARQUIVO


class Lugares:
    def __init__(self, organizacao, fluxo):
        self.fluxo = fluxo
        self._organizacao = organizacao
        self._modulos = [
            (modulo, receptor, receptor.destinos(organizacao, fluxo))
            for modulo, receptor in receptores_de_respostas(organizacao, fluxo)
        ]
        self.destinos = {destino.codigo: destino for _m, _r, destinos in self._modulos for destino in destinos}
        # where the files of the questions that ask for them go; without it, those questions are left out
        self.de_arquivos = next((codigo for codigo, destino in self.destinos.items() if ARQUIVO in destino.tipos), None)

    def opcoes(self, membro, atual=""):
        """The places the member may choose for an answer, by module, and the one it already has."""
        grupos = []
        for modulo, receptor, destinos in self._modulos:
            pode = receptor.pode(membro)
            escolhas = [
                (destino.codigo, destino.titulo)
                for destino in destinos
                if ARQUIVO not in destino.tipos and (pode or destino.codigo == atual)
            ]
            if escolhas:
                grupos.append((modulo.titulo, escolhas))
        return grupos

    def conferir(self, codigo, valor):
        self._receptor(codigo).conferir(self._organizacao, valor)

    def guardar(self, card, respostas, autor):
        """Gives each module its answers, {code: value}. A place that is gone takes nothing."""
        for _modulo, receptor, destinos in self._modulos:
            dele = {destino.codigo: respostas[destino.codigo] for destino in destinos if destino.codigo in respostas}
            if dele:
                receptor.guardar(self.fluxo, card, dele, autor)

    def no_modelo(self, codigo):
        """What flow templates call the place."""
        destino = self.destinos.get(codigo)
        return (destino.no_modelo or destino.codigo) if destino else ""

    def do_modelo(self, nome):
        """The code, in this flow, of the place a flow template names."""
        return next((codigo for codigo in self.destinos if self.no_modelo(codigo) == nome), "")

    def _receptor(self, codigo):
        return next(receptor for _m, receptor, destinos in self._modulos if any(d.codigo == codigo for d in destinos))
