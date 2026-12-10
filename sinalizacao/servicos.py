"""Changing a flow's color signals, with a line in the organization's audit log."""

from organizacoes import auditoria

from .models import Configuracao


def salvar_configuracao(fluxo, campos, *, por=None):
    configuracao, _criada = Configuracao.objects.update_or_create(fluxo=fluxo, defaults=campos)
    auditoria.registrar(fluxo.organizacao, "sinais_alterados", por, fluxo=fluxo.nome)
    return configuracao
