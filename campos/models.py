from django.db import models
from django.utils.translation import gettext_lazy as _

from modulos.campos.modelos import CampoBase, OpcaoBase, ValorBase
from trabalho.models import Fluxo


class CampoQuerySet(models.QuerySet):
    def visiveis_para(self, membro):
        """The fields of the flows the member sees."""
        return self.filter(organizacao_id=membro.organizacao_id, fluxo__in=Fluxo.objects.visiveis_para(membro))


class Campo(CampoBase):
    """A custom field of a flow's cards: what it is called, what kind of value it takes and whether the card faces on
    the board show it. A card shows the fields of every flow it is in."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    fluxo = models.ForeignKey(Fluxo, on_delete=models.CASCADE, related_name="campos")
    no_quadro = models.BooleanField(
        _("mostrar no quadro"), default=False, help_text=_("O valor aparece na capa do card, abaixo das tags.")
    )
    somar = models.BooleanField(
        _("somar nas colunas do quadro"),
        default=False,
        help_text=_("Só para os campos de número: o total dos cards de cada coluna aparece no alto dela."),
    )

    objects = CampoQuerySet.as_manager()

    class Meta(CampoBase.Meta):
        constraints = [models.UniqueConstraint(fields=["fluxo", "nome"], name="um_nome_por_fluxo")]


class Opcao(OpcaoBase):
    campo = models.ForeignKey(Campo, on_delete=models.CASCADE, related_name="opcoes")


class Valor(ValorBase):
    """A card's value for a field."""

    card = models.ForeignKey("trabalho.Card", on_delete=models.CASCADE, related_name="+")
    campo = models.ForeignKey(Campo, on_delete=models.CASCADE, related_name="valores")
    opcoes = models.ManyToManyField(Opcao, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["card", "campo"], name="um_valor_por_campo")]
