from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

# one entry holds at most a day
MAXIMO_DE_MINUTOS = 24 * 60


class Registro(models.Model):
    """Time a person spent on a card on a given day."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    card = models.ForeignKey("trabalho.Card", on_delete=models.CASCADE, related_name="registros_de_horas")
    # whose time it is; when the account is erased the hours stay with the card, credited to a removed person
    pessoa = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    dia = models.DateField(_("dia"))
    minutos = models.PositiveIntegerField(_("minutos"))
    descricao = models.CharField(_("o que foi feito"), max_length=300, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    # set when someone other than the person changes the entry, so everyone sees it was corrected
    corrigido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    corrigido_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-dia", "-criado_em", "-pk"]
        verbose_name = _("registro de horas")
        indexes = [models.Index(fields=["organizacao", "dia"]), models.Index(fields=["pessoa", "dia"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(minutos__gte=1, minutos__lte=MAXIMO_DE_MINUTOS), name="registro_de_horas_ate_um_dia"
            )
        ]

    def __str__(self):
        return f"{self.card_id} {self.dia} {self.minutos}"


class Previsao(models.Model):
    """The hours planned for a card, to compare with the hours recorded on it."""

    card = models.OneToOneField("trabalho.Card", on_delete=models.CASCADE, related_name="horas_previstas")
    minutos = models.PositiveIntegerField(_("horas previstas"))
    alterada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    alterada_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("horas previstas")


class Cronometro(models.Model):
    """A timer a member started on a card. Each member has at most one; stopping it records the time."""

    membro = models.OneToOneField("organizacoes.Membro", on_delete=models.CASCADE, related_name="cronometro")
    card = models.ForeignKey("trabalho.Card", on_delete=models.CASCADE, related_name="+")
    descricao = models.CharField(_("o que está fazendo"), max_length=300, blank=True)
    inicio = models.DateTimeField()

    class Meta:
        verbose_name = _("cronômetro")
