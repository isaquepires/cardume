from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Modelo(models.Model):
    """A flow template an organization saved from one of its flows: the columns, each with its type, WIP limit and
    expected hours, and the description. Cards, members and the modules' settings are not part of it."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    nome = models.CharField(_("nome"), max_length=120)
    descricao = models.TextField(_("descrição"), blank=True)
    # [{"nome", "tipo", "limite_wip", "tempo_estimado_horas"}], in order, as trabalho.servicos.criar_fluxo takes them
    colunas = models.JSONField(default=list)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome", "pk"]
        verbose_name = _("modelo de fluxo")

    def __str__(self):
        return self.nome
