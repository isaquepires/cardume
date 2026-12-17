from django.db import models
from django.utils.translation import gettext_lazy as _


class Inicio(models.Model):
    """When the work on a card is planned to start. Without one, the Gantt view starts the card's bar on the day it
    entered the flow; the bar ends on the card's due date, which belongs to the core."""

    card = models.OneToOneField("trabalho.Card", on_delete=models.CASCADE, related_name="inicio_previsto")
    data = models.DateField(_("início"))

    class Meta:
        verbose_name = _("início previsto")

    def __str__(self):
        return f"{self.card_id} {self.data}"
