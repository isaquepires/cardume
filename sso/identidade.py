"""What a provider says about whoever signed in there, whatever the protocol."""

from dataclasses import dataclass


class EntradaRecusada(Exception):
    """The sign-in did not go through; the message is for the person. `detalhe` is for the admin testing the setup."""

    def __init__(self, mensagem, detalhe=""):
        super().__init__(mensagem)
        self.detalhe = detalhe


@dataclass(frozen=True)
class Identidade:
    identificador: str  # the provider's own, which never changes
    email: str
    nome: str = ""
