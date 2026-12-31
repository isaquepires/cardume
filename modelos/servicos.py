"""Saving a flow as a template, deleting templates, creating flows from them and applying use kits."""

from django.db import transaction

from modulos import registro
from organizacoes import auditoria
from organizacoes import servicos as organizacoes
from trabalho import servicos as trabalho

from . import embutidos
from .models import Modelo


def salvar_como_modelo(fluxo, nome, *, por=None):
    """Saves the flow's columns (with their types, WIP limits and expected hours), description and the modules'
    setup of it as a template."""
    colunas = [
        {
            "nome": coluna.nome,
            "tipo": coluna.tipo,
            "limite_wip": coluna.limite_wip,
            "tempo_estimado_horas": coluna.tempo_estimado_horas,
            "sem_entrada_a_mao": coluna.sem_entrada_a_mao,
            "instrucoes": coluna.instrucoes,
        }
        for coluna in fluxo.colunas.order_by("ordem", "pk")
    ]
    modelo = Modelo.objects.create(
        organizacao=fluxo.organizacao,
        nome=nome.strip()[:120] or fluxo.nome,
        descricao=fluxo.descricao,
        colunas=colunas,
        modulos=registro.exportar_fluxo(fluxo.organizacao, fluxo),
        criado_por=por,
    )
    auditoria.registrar(fluxo.organizacao, "modelo_salvo", por, modelo=modelo.nome, fluxo=fluxo.nome)
    return modelo


def apagar_modelo(modelo, *, por=None):
    modelo.delete()
    auditoria.registrar(modelo.organizacao, "modelo_apagado", por, modelo=modelo.nome)


@transaction.atomic
def criar_fluxo(organizacao, nome, colunas, descricao, autor, *, privado=False, modulos=None):
    """Creates a flow from a template through the core's service and sets it up with the modules' part of the
    template. Returns the flow and the codes of the modules whose part was left out (off in the organization)."""
    fluxo = trabalho.criar_fluxo(organizacao, nome, autor, colunas=colunas, descricao=descricao, privado=privado)
    deixados = registro.importar_fluxo(organizacao, fluxo, modulos or {}, por=autor)
    return fluxo, deixados


@transaction.atomic
def aplicar_kit(organizacao, kit, *, por=None, desligar_outros=False, usar_vocabulario=False):
    """Turns on the kit's modules that the organization's plan has (and, with `desligar_outros`, off the others and
    off the core features the kit does without), creates the kit's tags and its flows. Returns the flows and the
    codes of the kit's modules out of the plan. With `usar_vocabulario`, the organization takes the kit's words for
    "card" and "flow" (keeping its own for what the kit does not name)."""
    do_plano = {modulo.codigo for modulo in registro.disponiveis(organizacao)}
    pedidos = set(kit.modulos) | {"modelos"}
    ligar = pedidos & do_plano
    atuais = {modulo.codigo for modulo in registro.ligados(organizacao)}
    organizacoes.escolher_modulos(organizacao, ligar if desligar_outros else atuais | ligar, por=por)
    if desligar_outros and kit.recursos_desligados:
        ligados = [codigo for codigo, ligado in organizacao.recursos.items() if ligado]
        organizacoes.escolher_recursos(
            organizacao, [codigo for codigo in ligados if codigo not in kit.recursos_desligados], por=por
        )
    if usar_vocabulario and kit.vocabulario:
        atual = organizacao.vocabulario or {}
        organizacoes.alterar_vocabulario(
            organizacao,
            {idioma: {**atual.get(idioma, {}), **termos} for idioma, termos in kit.vocabulario.items()},
            por=por,
        )
    for nome, cor in kit.tags:
        trabalho.criar_tag(organizacao, str(nome), cor)
    fluxos = []
    for chave, nome in kit.fluxos:
        embutido = embutidos.POR_CHAVE[chave]
        fluxo, _deixados = criar_fluxo(
            organizacao,
            str(nome),
            embutido.colunas_para_criar(),
            str(embutido.descricao),
            por,
            modulos=embutido.modulos_para_criar(),
        )
        fluxos.append(fluxo)
    auditoria.registrar(organizacao, "kit_aplicado", por, kit=str(kit.nome))
    return fluxos, sorted(pedidos - do_plano)
