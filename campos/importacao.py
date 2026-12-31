"""Custom fields as places for the columns of an imported file: the flow's own fields, and a new one made from the
column, for whoever may configure the flow."""

from functools import partial

from django.db.models import prefetch_related_objects
from django.utils.translation import gettext_lazy as _

from modulos.campos.leitura import ler, ler_novo, tipo_para
from modulos.importacao import Destino

from . import servicos


def destinos(fluxo, membro):
    campos = fluxo.campos.prefetch_related("opcoes") if fluxo is not None else []
    lugares = [
        Destino(f"campos.{campo.pk}", campo.nome, ler=partial(ler, campo), gravar=partial(_gravar, campo))
        for campo in campos
    ]
    if membro.pode("fluxos.configurar"):
        lugares.append(
            Destino("campos.novo", _("Campo novo, com o nome da coluna"), varias=True, ler=ler_novo, gravar=_gravar_novo)
        )
    return lugares


def _gravar(campo, _fluxo, _nome, valores, _leitor, _autor):
    servicos.gravar_em_lote(campo, valores)


def _gravar_novo(fluxo, nome, valores, leitor, autor):
    """Creates the field, of the type all of the column's values fit, and saves them."""
    tipo, opcoes = tipo_para(list(valores.values()), leitor)
    campo = servicos.criar_campo(fluxo, nome, tipo, opcoes, por=autor)
    prefetch_related_objects([campo], "opcoes")
    servicos.gravar_em_lote(campo, {card: ler(campo, valor, leitor) for card, valor in valores.items()})
