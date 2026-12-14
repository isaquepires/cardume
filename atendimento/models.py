import secrets

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


def _chave():
    return secrets.token_hex(5)


class Caixa(models.Model):
    """The organization's service inbox: its address is the installation's mailbox with the organization's key after a
    "+" (atendimento+<chave>@...), and new conversations become cards in `coluna`, led by `lider`."""

    organizacao = models.OneToOneField(
        "organizacoes.Organizacao", on_delete=models.CASCADE, related_name="caixa_de_atendimento"
    )
    chave = models.CharField(max_length=20, unique=True, default=_chave, editable=False)
    # where new conversations become cards; without one, they wait in the mailbox
    coluna = models.ForeignKey(
        "trabalho.Coluna", verbose_name=_("coluna"), null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    lider = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("líder"), null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    ativa = models.BooleanField(_("recebendo e-mails"), default=True)

    class Meta:
        verbose_name = _("caixa de atendimento")
        verbose_name_plural = _("caixas de atendimento")

    def __str__(self):
        return str(self.organizacao)
