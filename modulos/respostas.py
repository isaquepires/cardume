"""What the modules do with the answers people give on forms, besides the line each one gets in the card's
description: a contact's email, the value of a custom field, a file for the card. The forms module asks the ones that are
on (`Modulo.respostas_de_formulario`), and works without any of them."""

from dataclasses import dataclass

# the answer to a question that takes files: a list of uploads
ARQUIVO = "arquivo"


@dataclass(frozen=True)
class DestinoDaResposta:
    """A place an answer may go to.

    - `codigo`: starts with the module's code (`contatos.email`, `campos.12`);
    - `tipos`: the types of question it takes, as in `formularios.models.Pergunta.Tipo`. One that takes `ARQUIVO` gets
      the files of every question that asks for them, with nobody having to choose it;
    - `opcoes`: for a place that only takes some choices, which ones, to compare with a list question's;
    - `no_modelo`: what flow templates call it, when `codigo` has an id that only means something in this flow."""

    codigo: str
    titulo: str
    tipos: tuple[str, ...]
    opcoes: tuple[str, ...] | None = None
    no_modelo: str = ""


class ReceptorDeRespostas:
    """A module's side of the forms."""

    def destinos(self, organizacao, fluxo):
        """The places in the module an answer may go to; `fluxo` is None for a form without a column yet."""
        return []

    def pode(self, membro):
        """Whether the member, who may manage the forms, may send answers here too."""
        return True

    def conferir(self, organizacao, valor):
        """Refuses an answer that cannot be kept, with a ValidationError whoever answers will read."""

    def guardar(self, fluxo, card, respostas, autor):
        """Keeps the answers, {code: value}, about the card just created for them. A value is a text, a Decimal, a date,
        a bool or a list of uploads, as the question's type says. `autor` is None for a visitor: anyone may have written
        what they say, so it must not change, or show them, what the organization already has."""
        raise NotImplementedError
