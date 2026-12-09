"""Turns the names in the MODULOS setting into Django apps. Used by config/settings.py, before Django starts, so it
imports nothing from Django."""

from importlib.metadata import entry_points

GRUPO = "cardume.modulos"


def apps_dos_modulos(nomes):
    """Each name is the app path of a module (`contatos`, `minha_empresa.relatorios`) or the name a Python package
    publishes in the `cardume.modulos` entry point group (`horas = cardume_horas`). Repeated names count once."""
    publicados = {ponto.name: ponto.value for ponto in entry_points(group=GRUPO)}
    apps = []
    for nome in nomes:
        app = publicados.get(nome.strip(), nome.strip())
        if app and app not in apps:
            apps.append(app)
    return apps
