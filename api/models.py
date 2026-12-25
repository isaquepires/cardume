from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from organizacoes.models import Organizacao


class ChaveDeApi(models.Model):
    """An access key a person creates to use the API in one organization. It acts with that person's access, so it
    sees and changes only what they could on the pages. Only a hash of the key is stored: the key itself is shown
    once, when it is created."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="chaves_de_api")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chaves_de_api")
    nome = models.CharField(_("nome"), max_length=80)
    # the first characters, so people can tell their keys apart without the whole key
    prefixo = models.CharField(max_length=16)
    hash = models.CharField(max_length=64, unique=True)
    somente_leitura = models.BooleanField(_("somente leitura"), default=False)
    criada_em = models.DateTimeField(auto_now_add=True)
    expira_em = models.DateTimeField(_("expira em"), null=True, blank=True)
    usada_em = models.DateTimeField(_("usada em"), null=True, blank=True)
    revogada_em = models.DateTimeField(null=True, blank=True)
    revogada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-criada_em", "-pk"]
        verbose_name = _("chave de API")

    def __str__(self):
        return self.nome

    @property
    def expirada(self):
        return self.expira_em is not None and self.expira_em <= timezone.now()

    @property
    def ativa(self):
        return self.revogada_em is None and not self.expirada
