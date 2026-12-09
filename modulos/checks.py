"""System checks for the modules: they run on `manage.py check`, on every `runserver` and before the tests."""

from django.core.checks import Error, Tags, register
from django.urls import Resolver404, resolve

from .registro import CODIGO_VALIDO, instalados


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
