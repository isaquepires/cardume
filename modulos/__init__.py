"""Cardume's modules: optional Django apps that plug into the core (see docs/ARCHITECTURE.md, "Modules").

What a module needs: `from modulos import Aviso, Detalhe, ItemDeMenu, Modulo, Permissao, SinalDeCor, ligado`.
"""

from .registro import AMARELO, VERMELHO, Aviso, Detalhe, ItemDeMenu, Modulo, Permissao, SinalDeCor, ligado

__all__ = ["AMARELO", "VERMELHO", "Aviso", "Detalhe", "ItemDeMenu", "Modulo", "Permissao", "SinalDeCor", "ligado"]
