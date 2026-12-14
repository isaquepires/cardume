"""System checks for the modules: they run on `manage.py check`, on every `runserver` and before the tests."""

import re

from django.core.checks import Error, Tags, register
from django.urls import Resolver404, resolve

from .registro import CODIGO_VALIDO, instalados

PERMISSAO_VALIDA = re.compile(r"^[a-z][a-z0-9-]{1,30}\.[a-z][a-z0-9_]{1,40}$")


@register(Tags.urls)
def conferir_modulos(app_configs, **kwargs):
    erros = []
    vistos = set()
    for modulo in instalados():
        if not CODIGO_VALIDO.match(modulo.codigo):
            erros.append(
                Error(
                    f"Module code {modulo.codigo!r} is not valid.",
                    hint="Use 2 to 31 lowercase letters, digits or hyphens, starting with a letter.",
                    id="modulos.E001",
                )
            )
            continue
        if modulo.codigo in vistos:
            erros.append(Error(f"Two modules use the code {modulo.codigo!r}.", id="modulos.E002"))
        vistos.add(modulo.codigo)
        codigos = [permissao.codigo for permissao in modulo.permissoes]
        for codigo in codigos:
            if not PERMISSAO_VALIDA.match(codigo) or not codigo.startswith(f"{modulo.codigo}."):
                erros.append(
                    Error(
                        f"Permission code {codigo!r} of module {modulo.codigo!r} is not valid.",
                        hint=f"Start it with the module's code and a dot, as in {modulo.codigo}.ver.",
                        id="modulos.E004",
                    )
                )
        if len(set(codigos)) != len(codigos):
            erros.append(Error(f"Module {modulo.codigo!r} declares a permission twice.", id="modulos.E005"))
        instalados_agora = {outro.codigo for outro in instalados()}
        for outro in modulo.requer:
            if outro not in instalados_agora:
                erros.append(
                    Error(
                        f"Module {modulo.codigo!r} needs module {outro!r}, which is not installed.",
                        hint="Add it to MODULOS, or leave this module out.",
                        id="modulos.E006",
                    )
                )
        # a core route answering at /o/<slug>/<code>/ would hide the module's pages
        try:
            rota = resolve(f"/o/conferencia/{modulo.codigo}/")
        except Resolver404:
            continue
        if rota.namespace != modulo.codigo:
            erros.append(
                Error(
                    f"Module code {modulo.codigo!r} collides with a core route.",
                    hint="Choose another code.",
                    id="modulos.E003",
                )
            )
    return erros
