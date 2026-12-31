"""The contacts' custom fields: defining them, with a line in the organization's audit log, and their values."""

from django.db import transaction

from modulos.campos import valores as comum
from organizacoes import auditoria

from .models import CampoDeContato, OpcaoDeContato, ValorDeContato


def campos(organizacao):
    return list(CampoDeContato.objects.filter(organizacao=organizacao).prefetch_related("opcoes"))


def valores(contatos, campos):
    """The contacts' values for the fields, read at once, as {contact id: {field id: value}}."""
    lidos = {contato.pk: {} for contato in contatos}
    if lidos and campos:
        linhas = ValorDeContato.objects.filter(contato__in=lidos, campo__in=campos)
        for valor in linhas.select_related("campo", "pessoa").prefetch_related("opcoes"):
            lidos[valor.contato_id][valor.campo_id] = valor
    return lidos


def salvar_valores(contato, valores):
    """Saves the contact's values, given as {field: value} with the values of `ValoresForm`."""
    return comum.salvar(ValorDeContato, {"contato": contato}, valores)


def _registrar(campo, acao, por):
    auditoria.registrar(campo.organizacao, acao, por, campo=campo.nome)


@transaction.atomic
def salvar_campo(form, opcoes, *, por=None):
    novo = form.instance.pk is None
    campo = comum.salvar_campo(form, opcoes)
    _registrar(campo, "campo_de_contato_criado" if novo else "campo_de_contato_alterado", por)
    return campo


@transaction.atomic
def criar_campo(organizacao, nome, tipo, opcoes=(), *, por=None):
    """Creates a field for something being brought in, with a name the contacts do not have yet."""
    existentes = list(organizacao.campos_de_contato.values_list("nome", flat=True))
    campo = CampoDeContato.objects.create(
        organizacao=organizacao,
        nome=comum.nome_livre(nome, existentes),
        tipo=tipo,
        ordem=min(len(existentes) + 1, 32767),
    )
    OpcaoDeContato.objects.bulk_create(OpcaoDeContato(campo=campo, nome=opcao[:60]) for opcao in opcoes)
    _registrar(campo, "campo_de_contato_criado", por)
    return campo


def apagar_campo(campo, *, por=None):
    """Deletes the field and its values on every contact."""
    campo.delete()
    _registrar(campo, "campo_de_contato_apagado", por)


def exportar(contato):
    """The contact's values by the field's name, as people read them, for the export of their data."""
    linhas = contato.valores.select_related("campo", "pessoa").prefetch_related("opcoes").order_by("campo__ordem", "campo__pk")
    return {valor.campo.nome: valor.mostrar() for valor in linhas}


def dados_pessoais(usuario, organizacoes):
    """The contacts whose person fields name the member, by number only: the contact's data is not theirs."""
    linhas = ValorDeContato.objects.filter(pessoa=usuario, campo__organizacao__in=organizacoes)
    return [
        {"organizacao": slug, "contato": contato, "campo": campo}
        for slug, contato, campo in linhas.order_by("campo__organizacao__slug", "contato", "campo__ordem").values_list(
            "campo__organizacao__slug", "contato", "campo__nome"
        )
    ]
