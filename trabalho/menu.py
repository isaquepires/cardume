"""The flows in the side menu: the person's favorites first, then the others by category."""

import unicodedata
from dataclasses import dataclass, field

from django.utils.translation import gettext as _

from .models import Fluxo

# the cookie that remembers a person closed the list of flows (written by cardume.js)
COOKIE = "menu"


@dataclass
class Grupo:
    """Flows that stand together in the menu. `chave` names the group in the browser, which remembers the closed ones."""

    chave: str
    titulo: str
    fluxos: list = field(default_factory=list)


def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.casefold()) if not unicodedata.combining(c))


def categorias(membro):
    """The categories of the flows the member sees, in alphabetical order; the ones of flows out of their sight are
    not told."""
    usadas = Fluxo.objects.visiveis_para(membro).exclude(categoria="").order_by().values_list("categoria", flat=True)
    return sorted(set(usadas), key=_sem_acento)


def por_categoria(fluxos, outros=None):
    """The flows in groups by category, in alphabetical order, with the ones that have none at the end. `outros` is
    the name over those; left out, they only get one when there are categories to tell them from."""
    grupos = {}
    for fluxo in fluxos:
        grupos.setdefault(fluxo.categoria, []).append(fluxo)
    sem_categoria = grupos.pop("", [])
    lista = [Grupo(f"c-{nome}", nome, grupos[nome]) for nome in sorted(grupos, key=_sem_acento)]
    if sem_categoria:
        titulo = outros if outros is not None else _("Outros fluxos") if lista else ""
        lista.append(Grupo("outros", titulo, sem_categoria))
    return lista


def grupos_de_fluxos(membro):
    """The flows in use the member sees, in groups. Each flow is in one group only: a favorite leaves its category."""
    fluxos = Fluxo.objects.visiveis_para(membro).com_favorito(membro).filter(arquivado=False)
    favoritos, demais = [], []
    for fluxo in fluxos.only("pk", "nome", "categoria", "cor", "privado"):
        (favoritos if fluxo.favorito else demais).append(fluxo)
    if not favoritos:
        return por_categoria(demais)
    return [Grupo("favoritos", _("Favoritos"), favoritos), *por_categoria(demais, _("Outros fluxos"))]
