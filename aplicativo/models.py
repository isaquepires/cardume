from django.db import models
from django.utils.translation import gettext_lazy as _

from organizacoes.models import Organizacao


class Aplicativo(models.Model):
    """What the organization chose for its app; without it, the app takes the organization's name, color and logo."""

    organizacao = models.OneToOneField(Organizacao, on_delete=models.CASCADE, primary_key=True, related_name="aplicativo")
    nome_curto = models.CharField(_("nome curto"), max_length=30, blank=True)
    # a square PNG written by icones.preparar, never the uploaded file itself
    icone = models.BinaryField(null=True)
    # goes up each time the icon changes, so the pages know the icon's address without reading it
    versao_do_icone = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = _("aplicativo")
        verbose_name_plural = _("aplicativos")

    def __str__(self):
        return self.nome_curto or self.organizacao.nome
