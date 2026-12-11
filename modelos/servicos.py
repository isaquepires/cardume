"""Saving a flow as a template, deleting templates and creating flows from them."""

from organizacoes import auditoria
from trabalho import servicos as trabalho

from .models import Modelo


def salvar_como_modelo(fluxo, nome, *, por=None):
    """Saves the flow's columns (with their types, WIP limits and expected hours) and description as a template."""
    colunas = [
        {
            "nome": coluna.nome,
            "tipo": coluna.tipo,
            "limite_wip": coluna.limite_wip,
            "tempo_estimado_horas": coluna.tempo_estimado_horas,
        }
        for coluna in fluxo.colunas.order_by("ordem", "pk")
    ]
    modelo = Modelo.objects.create(
        organizacao=fluxo.organizacao,
        nome=nome.strip()[:120] or fluxo.nome,
        descricao=fluxo.descricao,
        colunas=colunas,
        criado_por=por,
    )
    auditoria.registrar(fluxo.organizacao, "modelo_salvo", por, modelo=modelo.nome, fluxo=fluxo.nome)
    return modelo


def apagar_modelo(modelo, *, por=None):
    modelo.delete()
    auditoria.registrar(modelo.organizacao, "modelo_apagado", por, modelo=modelo.nome)


def criar_fluxo(organizacao, nome, colunas, descricao, autor, *, privado=False):
    """Creates a flow from a template's columns, through the core's service."""
    return trabalho.criar_fluxo(organizacao, nome, autor, colunas=colunas, descricao=descricao, privado=privado)
