"""Saving custom fields and their values, whatever they belong to. The callers say what changed where it matters (a
timeline, the audit log)."""

from django.db import models, transaction

from .modelos import Tipo

# where each type keeps its value; the ones with choices keep them in `opcoes`
COLUNA_DO_TIPO = {
    Tipo.TEXTO: "texto",
    Tipo.PARAGRAFO: "texto",
    Tipo.LINK: "texto",
    Tipo.NUMERO: "numero",
    Tipo.DATA: "data",
    Tipo.SIM_NAO: "sim",
    Tipo.PESSOA: "pessoa",
}


@transaction.atomic
def salvar_campo(form, opcoes):
    """Creates or changes a field from its valid form and, for list fields, the valid formset of its choices."""
    campo = form.save()
    if campo.tem_opcoes:
        opcoes.instance = campo
        opcoes.save()
    else:
        campo.opcoes.all().delete()
    return campo


def nome_livre(nome, existentes):
    """The name for a field being brought in, with a number when one of the existing ones has it already."""
    existentes = {existente.casefold() for existente in existentes}
    nome = base = nome.strip()[:60]
    numero = 2
    while nome.casefold() in existentes:
        sufixo = f" ({numero})"
        nome, numero = base[: 60 - len(sufixo)] + sufixo, numero + 1
    return nome


def _comparavel(valor):
    if isinstance(valor, (list, tuple, set, models.QuerySet)):
        return frozenset(item.pk for item in valor)
    if isinstance(valor, models.Model):
        return valor.pk
    return valor


def _vazio(valor):
    return valor is None or valor == "" or valor == frozenset()


@transaction.atomic
def salvar(modelo, dono, valores):
    """Saves the values, given as {field: value} with the values of `ValoresForm` (None, "" or an empty list for no
    value), in the module's `modelo`, for what `dono` says ({"card": card}). Returns the names of the fields that
    changed."""
    atuais = {
        valor.campo_id: valor
        for valor in modelo.objects.filter(**dono, campo__in=valores).select_related("campo").prefetch_related("opcoes")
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
        valor = atual or modelo(**dono, campo=campo)
        valor.texto, valor.numero, valor.data, valor.sim, valor.pessoa = "", None, None, None, None
        if not campo.tem_opcoes:
            setattr(valor, COLUNA_DO_TIPO[campo.tipo], novo)
        valor.save()
        if campo.tem_opcoes:
            valor.opcoes.set(novo if campo.tipo == Tipo.VARIAS else [novo])
    return alterados


@transaction.atomic
def gravar_em_lote(modelo, dono, campo, valores):
    """Saves the field's values for many owners that have none yet, given as {owner: value} like in `salvar`; `dono`
    is the name of their column ("card")."""
    coluna = COLUNA_DO_TIPO.get(campo.tipo)
    novos = {quem: novo for quem, novo in valores.items() if not _vazio(_comparavel(novo))}
    linhas = modelo.objects.bulk_create(
        modelo(**{dono: quem}, campo=campo, **({coluna: novo} if coluna else {})) for quem, novo in novos.items()
    )
    if campo.tem_opcoes:
        ligacao = modelo.opcoes.through
        # the columns of the link are called after the module's own models
        do_valor, da_opcao = (modelo.opcoes.field.m2m_field_name(), modelo.opcoes.field.m2m_reverse_field_name())
        ligacao.objects.bulk_create(
            ligacao(**{do_valor: linha, da_opcao: opcao})
            for linha, novo in zip(linhas, novos.values(), strict=True)
            for opcao in dict.fromkeys(novo if campo.tipo == Tipo.VARIAS else [novo])
        )
