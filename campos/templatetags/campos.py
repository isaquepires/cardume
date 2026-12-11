from django import template

from ..forms import ValoresForm
from ..models import Campo, Valor

register = template.Library()


@register.simple_tag
def total_de_campos(fluxo):
    return fluxo.campos.count()


@register.simple_tag(takes_context=True)
def campos_do_card(context, card, vinculos):
    """The card's custom fields, grouped by the flows the member sees it in: each group has the flow, the fields with
    their values (None when empty) and, for whoever may edit the card, the form to change them."""
    organizacao, membro = context["organizacao"], context["membro"]
    # flows with the custom fields turned off keep their fields and values, out of sight
    fluxos = [vinculo.fluxo for vinculo in vinculos if "campos" not in (vinculo.fluxo.modulos_desligados or [])]
    campos = list(Campo.objects.filter(fluxo__in=fluxos).prefetch_related("opcoes"))
    valores = {
        valor.campo_id: valor
        for valor in Valor.objects.filter(card=card, campo__in=campos)
        .select_related("campo", "pessoa")
        .prefetch_related("opcoes")
    }
    pode_editar = membro.pode("cards.editar")
    grupos = []
    for fluxo in fluxos:
        do_fluxo = [campo for campo in campos if campo.fluxo_id == fluxo.pk]
        if not do_fluxo:
            continue
        mostrar = []
        for campo in do_fluxo:
            valor = valores.get(campo.pk)
            mostrar.append((campo, valor if valor and valor.mostrar() else None))
        form = None
        if pode_editar:
            form = ValoresForm(campos=do_fluxo, valores=valores, organizacao=organizacao, prefix=f"fluxo{fluxo.pk}")
        grupos.append({"fluxo": fluxo, "campos": mostrar, "form": form})
    return grupos
