"""Custom fields: defining them, with a line in the organization's audit log, and saving the cards' values, with a
line in the card's timeline."""

from django.db import models, transaction

from organizacoes import auditoria
from trabalho import servicos as trabalho

from .models import Campo, Opcao, Valor


def _registrar(campo, acao, por):
    auditoria.registrar(campo.organizacao, acao, por, campo=campo.nome, fluxo=campo.fluxo.nome)


@transaction.atomic
def salvar_campo(form, opcoes, *, por=None):
    """Creates or changes a field from its valid form and, for list fields, the valid formset of its choices."""
    novo = form.instance.pk is None
    campo = form.save()
    if campo.tem_opcoes:
        opcoes.instance = campo
        opcoes.save()
    else:
        campo.opcoes.all().delete()
    _registrar(campo, "campo_criado" if novo else "campo_alterado", por)
    return campo


def apagar_campo(campo, *, por=None):
    """Deletes the field and its values on every card."""
    campo.delete()
    _registrar(campo, "campo_apagado", por)


def _comparavel(valor):
    if isinstance(valor, (list, tuple, set, models.QuerySet)):
        return frozenset(item.pk for item in valor)
    if isinstance(valor, models.Model):
        return valor.pk
    return valor


def _vazio(valor):
    return valor is None or valor == "" or valor == frozenset()


@transaction.atomic
def salvar_valores(card, valores, autor):
    """Saves the card's values, given as {field: value} with the values of `ValoresForm` (None, "" or an empty list
    for no value), and writes in the card's timeline which fields changed. Returns their names."""
    atuais = {
        valor.campo_id: valor
        for valor in Valor.objects.filter(card=card, campo__in=valores).select_related("campo").prefetch_related("opcoes")
    }
    alterados = []
    for campo, novo in valores.items():
        atual = atuais.get(campo.pk)
        antes = _comparavel(atual.valor()) if atual else None
        depois = _comparavel(novo)
        if (_vazio(antes) and _vazio(depois)) or antes == depois:
            continue
        alterados.append(campo.nome)
        if _vazio(depois):
            atual.delete()
            continue
        valor = atual or Valor(card=card, campo=campo)
        valor.texto, valor.numero, valor.data, valor.sim, valor.pessoa = "", None, None, None, None
        Tipo = Campo.Tipo
        if campo.tipo in (Tipo.TEXTO, Tipo.PARAGRAFO, Tipo.LINK):
            valor.texto = novo
        elif campo.tipo == Tipo.NUMERO:
            valor.numero = novo
        elif campo.tipo == Tipo.DATA:
            valor.data = novo
        elif campo.tipo == Tipo.SIM_NAO:
            valor.sim = novo
        elif campo.tipo == Tipo.PESSOA:
            valor.pessoa = novo
        valor.save()
        if campo.tem_opcoes:
            valor.opcoes.set(novo if campo.tipo == Tipo.VARIAS else [novo])
    trabalho.registrar_edicao(card, autor, alterados)
    return alterados


def exportar_fluxo(fluxo):
    """The flow's fields, with their choices, for flow templates and use kits."""
    campos = [
        {
            "nome": campo.nome,
            "tipo": campo.tipo,
            "no_quadro": campo.no_quadro,
            "ordem": campo.ordem,
            "opcoes": [opcao.nome for opcao in campo.opcoes.all()],
        }
        for campo in fluxo.campos.prefetch_related("opcoes")
    ]
    return {"campos": campos} if campos else None


@transaction.atomic
def importar_fluxo(fluxo, dados, por=None):
    """Creates the fields `exportar_fluxo` gave in the new flow, leaving out names it already has and unknown types."""
    existentes = {nome.casefold() for nome in fluxo.campos.values_list("nome", flat=True)}
    for item in dados.get("campos", []):
        nome = str(item.get("nome", "")).strip()[:60]
        tipo = item.get("tipo")
        if not nome or nome.casefold() in existentes or tipo not in Campo.Tipo.values:
            continue
        ordem = item.get("ordem")
        campo = Campo.objects.create(
            organizacao_id=fluxo.organizacao_id,
            fluxo=fluxo,
            nome=nome,
            tipo=tipo,
            no_quadro=bool(item.get("no_quadro")),
            ordem=ordem if isinstance(ordem, int) and 0 <= ordem < 32768 else len(existentes) + 1,
        )
        if campo.tem_opcoes:
            nomes = dict.fromkeys(str(opcao).strip()[:60] for opcao in item.get("opcoes", []) if str(opcao).strip())
            Opcao.objects.bulk_create([Opcao(campo=campo, nome=opcao) for opcao in nomes])
        existentes.add(nome.casefold())
        _registrar(campo, "campo_criado", por)
