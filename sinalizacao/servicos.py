"""Changing a flow's color signals, with a line in the organization's audit log."""

from django.core.exceptions import ValidationError

from organizacoes import auditoria

from .models import Configuracao


def salvar_configuracao(fluxo, campos, *, por=None):
    configuracao, _criada = Configuracao.objects.update_or_create(fluxo=fluxo, defaults=campos)
    auditoria.registrar(fluxo.organizacao, "sinais_alterados", por, fluxo=fluxo.nome)
    return configuracao


CAMPOS = ("dias_antes_do_prazo", "dias_parado_amarelo", "dias_parado_vermelho", "coluna_vermelho")


def exportar_fluxo(fluxo):
    """The flow's limits, when it changed them, for flow templates and use kits."""
    configuracao = Configuracao.objects.filter(fluxo=fluxo).first()
    return {campo: getattr(configuracao, campo) for campo in CAMPOS} if configuracao else None


def importar_fluxo(fluxo, dados, por=None):
    """Sets the new flow's limits from `exportar_fluxo`, keeping the defaults for what is missing; limits that do not
    fit (red before yellow, values out of range) are left out as a whole."""
    padrao = Configuracao(fluxo=fluxo)
    campos = {campo: dados.get(campo, getattr(padrao, campo)) for campo in CAMPOS}
    configuracao = Configuracao(fluxo=fluxo, **campos)
    try:
        configuracao.full_clean(exclude=["fluxo"])
    except (ValidationError, TypeError):
        return
    amarelo, vermelho = campos["dias_parado_amarelo"], campos["dias_parado_vermelho"]
    if amarelo is not None and vermelho is not None and vermelho <= amarelo:
        return
    salvar_configuracao(fluxo, campos, por=por)
