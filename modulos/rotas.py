"""The routes of the installed modules, mounted by config/urls.py under /o/<slug>/<code>/."""

from django.urls import include, path

from .registro import instalados


def rotas_dos_modulos():
    return [
        path(f"o/<slug:slug>/{modulo.codigo}/", include((modulo.urls, modulo.codigo)))
        for modulo in instalados()
        if modulo.urls
    ]
