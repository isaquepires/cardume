"""Creating, changing and deleting automations, with a line in the organization's audit log for each."""

from organizacoes import auditoria

from .models import Automacao


def _registrar(regra, acao, por):
    auditoria.registrar(regra.organizacao, acao, por, automacao=regra.nome, fluxo=regra.coluna.fluxo.nome)


def criar_automacao(organizacao, campos, *, por=None):
    regra = Automacao.objects.create(organizacao=organizacao, criada_por=por, **campos)
    _registrar(regra, "automacao_criada", por)
    return regra


def alterar_automacao(regra, campos, *, por=None):
    for campo, valor in campos.items():
        setattr(regra, campo, valor)
    regra.save()
    _registrar(regra, "automacao_alterada", por)
    return regra


def apagar_automacao(regra, *, por=None):
    regra.delete()
    _registrar(regra, "automacao_apagada", por)
