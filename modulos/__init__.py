"""Cardume's modules: optional Django apps that plug into the core (see docs/ARCHITECTURE.md, "Modules").

What a module needs: `from modulos import Detalhe, ItemDeMenu, Modulo, Permissao, SinalDeCor, ligado`.
"""

from .registro import AMARELO, VERMELHO, Detalhe, ItemDeMenu, Modulo, Permissao, SinalDeCor, ligado

__all__ = ["AMARELO", "VERMELHO", "Detalhe", "ItemDeMenu", "Modulo", "Permissao", "SinalDeCor", "ligado"]
