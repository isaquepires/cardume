from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Versao(models.Model):
    """One saved text of a card's description. The newest one is the current description.

    `original` marks the text the card had before its first change with the module on, kept so that change can be
    undone; who wrote it and when is not known."""

    card = models.ForeignKey("trabalho.Card", on_delete=models.CASCADE, related_name="+")
    texto = models.TextField(blank=True)
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    original = models.BooleanField(default=False)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criada_em", "-pk"]
        verbose_name = _("versão da descrição")

    def __str__(self):
        return f"#{self.card_id} {self.criada_em:%Y-%m-%d %H:%M}"
