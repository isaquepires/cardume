from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _


class Configuracao(models.Model):
    """When a flow's cards turn yellow or red. A flow that never changed it uses the defaults below; an empty field
    turns that signal off."""

    class Vezes(models.IntegerChoices):
        UMA_E_MEIA = 150, _("1,5 vez o tempo previsto")
        DUAS = 200, _("2 vezes o tempo previsto")
        TRES = 300, _("3 vezes o tempo previsto")

    fluxo = models.OneToOneField("trabalho.Fluxo", on_delete=models.CASCADE, related_name="sinalizacao")
    dias_antes_do_prazo = models.PositiveSmallIntegerField(
        _("amarelo quando faltarem"),
        null=True,
        blank=True,
        default=2,
        validators=[MaxValueValidator(60)],
        help_text=_("Dias para o prazo. Com zero, só no dia do prazo."),
    )
    dias_parado_amarelo = models.PositiveSmallIntegerField(
        _("amarelo depois de"),
        null=True,
        blank=True,
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
        help_text=_("Dias sem nada novo na linha do tempo do card."),
    )
    dias_parado_vermelho = models.PositiveSmallIntegerField(
        _("vermelho depois de"),
        null=True,
        blank=True,
        default=7,
        validators=[MinValueValidator(1), MaxValueValidator(365)],
        help_text=_("Dias sem nada novo na linha do tempo do card."),
    )
    coluna_vermelho = models.PositiveSmallIntegerField(
        _("vermelho quando passar de"),
        choices=Vezes.choices,
        null=True,
        blank=True,
        default=Vezes.DUAS,
        help_text=_("Só nas colunas com horas previstas. O amarelo vem quando o card passa do previsto."),
    )
    alterada_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("configuração dos sinais de cor")

    def __str__(self):
        return str(self.fluxo)
