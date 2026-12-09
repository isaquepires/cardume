"""Cardume's modules: optional Django apps that plug into the core (see docs/ARCHITECTURE.md, "Modules").

What a module needs: `from modulos import ItemDeMenu, Modulo, Permissao, ligado`.
"""

from .registro import ItemDeMenu, Modulo, Permissao, ligado

__all__ = ["ItemDeMenu", "Modulo", "Permissao", "ligado"]
