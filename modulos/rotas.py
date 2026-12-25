"""The routes of the installed modules, mounted by config/urls.py: an organization's pages under /o/<slug>/<code>/,
and the ones outside any organization under /<code>/."""

from django.urls import include, path

from .registro import instalados


def rotas_dos_modulos():
    return [
        path(f"o/<slug:slug>/{modulo.codigo}/", include((modulo.urls, modulo.codigo)))
        for modulo in instalados()
        if modulo.urls
    ] + [
        path(f"{modulo.codigo}/", include((modulo.urls_gerais, f"{modulo.codigo}-geral")))
        for modulo in instalados()
        if modulo.urls_gerais
    ]
