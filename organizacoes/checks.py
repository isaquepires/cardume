"""System checks for the installation's brand: a wrong setting stops `migrate` and `runserver` with a clear message."""

from django.conf import settings
from django.core.checks import Error, register
from django.core.exceptions import ValidationError

from .marca import validar_cor


@register()
def conferir_marca(app_configs, **kwargs):
    erros = []
    if settings.MARCA_COR:
        try:
            validar_cor(settings.MARCA_COR)
        except ValidationError as erro:
            erros.append(Error(f"MARCA_COR: {' '.join(erro.messages)}", id="organizacoes.E001"))
    if not settings.CODIGO_FONTE.strip():
        erros.append(
            Error(
                "CODIGO_FONTE is empty.",
                hint="The AGPL requires offering the source code to the system's users: set the address of its repository.",
                id="organizacoes.E002",
            )
        )
    return erros
