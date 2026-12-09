"""The module registry: which modules the installation has, which ones each organization may use (its plan) and which
ones it has turned on."""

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
class Permissao:
    """Something a member may do. Admins can do everything; the built-in member and guest profiles get the permissions
    marked for them (`membros`, `convidados`); custom profiles get the ones the organization's admins tick.

    The code is `<area>.<action>`, such as `cards.editar`; a module's codes start with the module's code
    (`horas.registrar`)."""

    codigo: str
    titulo: str
    membros: bool = True
    convidados: bool = False


@dataclass(frozen=True)
class Modulo:
    """What a module tells the core about itself. Set it as the `modulo` attribute of the app's AppConfig.

    - `codigo`: short and unique, also the start of its URLs (`/o/<slug>/<codigo>/`) and their namespace;
    - `paineis`: places in the core's pages (`card`) and the template the module renders in each one;
    - `urls`: path of the module's URL module, if it has pages;
    - `permissoes`: what members may do in the module, checked with `membro.pode(codigo)`;
    - `ligado_por_padrao`: whether organizations that never chose start with it on;
    - `periodicas`: dotted paths of functions the worker (`manage.py trabalhador`) calls every round, with no
      arguments; each one checks for itself which organizations have the module on.
    """

    codigo: str
    titulo: str
    descricao: str = ""
    menu: tuple[ItemDeMenu, ...] = ()
    paineis: dict[str, str] = field(default_factory=dict, hash=False)
    urls: str | None = None
    permissoes: tuple[Permissao, ...] = ()
    ligado_por_padrao: bool = True
    periodicas: tuple[str, ...] = ()


def instalados():
    """The installation's modules, in the order of INSTALLED_APPS."""
    return [config.modulo for config in apps.get_app_configs() if isinstance(getattr(config, "modulo", None), Modulo)]


def obter(codigo):
    return next((modulo for modulo in instalados() if modulo.codigo == codigo), None)


def disponiveis(organizacao):
    """The installed modules the organization may use: those of its plan, or all of them when it has no plan."""
    return [modulo for modulo in instalados() if _disponivel(organizacao, modulo)]


def ligado(organizacao, codigo):
    """Whether the module is installed, in the organization's plan and turned on by it."""
    modulo = obter(codigo)
    return modulo is not None and _disponivel(organizacao, modulo) and _ligado(organizacao, modulo)


def ligados(organizacao):
    """The modules turned on in the organization."""
    return [modulo for modulo in disponiveis(organizacao) if _ligado(organizacao, modulo)]


def _disponivel(organizacao, modulo):
    plano = organizacao.plano
    return plano is None or modulo.codigo in plano.modulos


def _ligado(organizacao, modulo):
    return bool(organizacao.estado_dos_modulos.get(modulo.codigo, modulo.ligado_por_padrao))
