"""The module registry: which modules the installation has and which ones each organization has turned on."""

import re
from dataclasses import dataclass, field

from django.apps import apps

CODIGO_VALIDO = re.compile(r"^[a-z][a-z0-9-]{1,30}$")


@dataclass(frozen=True)
class ItemDeMenu:
    """A link in the top bar. `url` is the name of a module route that takes only the organization's slug."""

    titulo: str
    url: str


@dataclass(frozen=True)
class Modulo:
    """What a module tells the core about itself. Set it as the `modulo` attribute of the app's AppConfig.

    - `codigo`: short and unique, also the start of its URLs (`/o/<slug>/<codigo>/`) and their namespace;
    - `paineis`: places in the core's pages (`card`) and the template the module renders in each one;
    - `urls`: path of the module's URL module, if it has pages;
    - `ligado_por_padrao`: whether organizations that never chose start with it on.
    """

    codigo: str
    titulo: str
    descricao: str = ""
    menu: tuple[ItemDeMenu, ...] = ()
    paineis: dict[str, str] = field(default_factory=dict, hash=False)
    urls: str | None = None
    ligado_por_padrao: bool = True


def instalados():
    """The installation's modules, in the order of INSTALLED_APPS."""
    return [config.modulo for config in apps.get_app_configs() if isinstance(getattr(config, "modulo", None), Modulo)]


def obter(codigo):
    return next((modulo for modulo in instalados() if modulo.codigo == codigo), None)


def ligado(organizacao, codigo):
    """Whether the module is installed and turned on in the organization."""
    modulo = obter(codigo)
    return modulo is not None and _ligado(organizacao, modulo)


def ligados(organizacao):
    """The modules turned on in the organization."""
    return [modulo for modulo in instalados() if _ligado(organizacao, modulo)]


def _ligado(organizacao, modulo):
    return bool(organizacao.estado_dos_modulos.get(modulo.codigo, modulo.ligado_por_padrao))
