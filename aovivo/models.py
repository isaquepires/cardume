from django.db import models

from trabalho.models import Card, Fluxo


class FluxoMudou(models.Model):
    """When something a flow's pages show last changed."""

    fluxo = models.OneToOneField(Fluxo, on_delete=models.CASCADE, primary_key=True, related_name="+")
    em = models.DateTimeField()


class CardMudou(models.Model):
    """When something the card's page shows last changed."""

    card = models.OneToOneField(Card, on_delete=models.CASCADE, primary_key=True, related_name="+")
    em = models.DateTimeField()
