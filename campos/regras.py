"""What the custom fields add to the core: lines on the card faces of the board and a part of a person's data export."""

from decimal import Decimal

from modulos import Detalhe

from .models import Campo, Valor


def detalhes_da_capa(vinculos):
    """The values of the fields marked to show on the board, in the fields' order."""
    campos = list(Campo.objects.filter(fluxo_id__in={vinculo.fluxo_id for vinculo in vinculos}, no_quadro=True))
    if not campos:
        return
    valores = {
        (valor.card_id, valor.campo_id): valor
        for valor in Valor.objects.filter(campo__in=campos, card_id__in={vinculo.card_id for vinculo in vinculos})
        .select_related("campo", "pessoa")
        .prefetch_related("opcoes")
    }
    for vinculo in vinculos:
        for campo in campos:
            valor = valores.get((vinculo.card_id, campo.pk))
            texto = valor.mostrar(curto=True) if valor and campo.fluxo_id == vinculo.fluxo_id else ""
            if texto:
                yield vinculo, Detalhe(campo.nome, texto, _na_planilha(valor))


def _na_planilha(valor):
    """A number stays a number, with no cents when it has none, and a date a date; the rest goes in whole."""
    if valor.campo.tipo == Campo.Tipo.NUMERO:
        return valor.numero.quantize(Decimal(1)) if valor.numero == valor.numero.to_integral_value() else valor.numero
    if valor.campo.tipo == Campo.Tipo.DATA:
        return valor.data
    return valor.mostrar()


def dados_pessoais(usuario, organizacoes):
    """The cards whose person fields name the person."""
    valores = (
        Valor.objects.filter(pessoa=usuario, campo__organizacao_id__in=organizacoes)
        .select_related("campo__fluxo", "campo__organizacao", "card")
        .order_by("campo__organizacao__slug", "card__numero", "campo__ordem")
    )
    return [
        {
            "organizacao": valor.campo.organizacao.slug,
            "card": valor.card.numero,
            "fluxo": valor.campo.fluxo.nome,
            "campo": valor.campo.nome,
        }
        for valor in valores
    ]
