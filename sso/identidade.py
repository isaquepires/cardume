"""What a provider says about whoever signed in there, whatever the protocol."""

import re
from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils.translation import gettext as _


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

    @classmethod
    def ler(cls, identificador, email, nome):
        """From the provider's raw values; without a valid email there is nobody to look for."""
        email = str(email or "").strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            raise EntradaRecusada(_("O provedor da empresa não informou o seu e-mail.")) from None
        return cls(str(identificador)[:255], email, re.sub(r"\s+", " ", str(nome or "").strip())[:150])
