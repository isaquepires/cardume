"""What the custom fields add to the core: lines on the card faces of the board, results in the search and a part of a
person's data export."""

from decimal import Decimal

from django.db.models import F, Sum
from django.urls import reverse
from django.utils.translation import gettext as _

from modulos import Detalhe
from modulos.busca import Achado, filtro, grupo
from modulos.campos.modelos import numero_curto
from trabalho.models import Card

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


def resumos_das_colunas(fluxo, vinculos):
    """The sum, in each column, of the fields marked to be added up. A column where no card has a value gets none."""
    campos = list(Campo.objects.filter(fluxo=fluxo, somar=True, tipo=Campo.Tipo.NUMERO))
    if not campos:
        return
    somas = (
        Valor.objects.filter(campo__in=campos, card__vinculos__in=vinculos)
        .order_by()
        .values_list("card__vinculos__coluna", "campo")
        .annotate(total=Sum("numero"))
    )
    totais = {(coluna, campo): total for coluna, campo, total in somas}
    for coluna in dict.fromkeys(coluna for coluna, _campo in totais):
        for campo in campos:
            if (total := totais.get((coluna, campo.pk))) is not None:
                yield coluna, Detalhe(campo.nome, numero_curto(total))


def _na_planilha(valor):
    """A number stays a number, with no cents when it has none, and a date a date; the rest goes in whole."""
    if valor.campo.tipo == Campo.Tipo.NUMERO:
        return valor.numero.quantize(Decimal(1)) if valor.numero == valor.numero.to_integral_value() else valor.numero
    if valor.campo.tipo == Campo.Tipo.DATA:
        return valor.data
    return valor.mostrar()


def buscar(membro, texto, limite):
    """The cards with the text in a field of one of the flows they are in, among the cards and flows the member sees."""
    slug = membro.organizacao.slug
    achados = Valor.objects.filter(
        filtro(texto, "texto", "opcoes__nome"),
        campo__in=Campo.objects.visiveis_para(membro).exclude(fluxo__modulos_desligados__contains=["campos"]),
        campo__fluxo__vinculos__card=F("card"),
        card__in=Card.objects.visiveis_para(membro),
    ).values("pk")
    valores = Valor.objects.filter(pk__in=achados).select_related("card", "campo", "pessoa").prefetch_related("opcoes")
    yield grupo(
        "campos", _("Campos personalizados"), valores.order_by("-alterado_em", "-pk"), limite,
        lambda valor: Achado(
            f"#{valor.card.numero} {valor.card.titulo}",
            reverse("trabalho:card", args=[slug, valor.card.numero]),
            onde=f"{valor.campo.nome}: {valor.mostrar(curto=True)}",
        ),
    )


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
