from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from organizacoes.models import Membro, Organizacao


class Notificacao(models.Model):
    """Something to tell a person by email. It waits here a short while, so that what happens close together goes in
    a single email, and goes away once sent. It points to what it is about instead of copying it, and the email is
    written when sent, in the person's language, with what they can still see."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="+")
    destinatario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    # one of servicos.DO_NUCLEO's codes, or a module's Aviso code
    tipo = models.CharField(max_length=60)
    # None when the system did it; dados["automacao"] then names the automation, if it was one
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    card = models.ForeignKey("trabalho.Card", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    tarefa = models.ForeignKey("trabalho.Tarefa", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    comentario = models.ForeignKey("trabalho.Evento", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    # for a module's notice, the page it is about
    caminho = models.CharField(max_length=300, blank=True)
    dados = models.JSONField(default=dict, blank=True)
    criada_em = models.DateTimeField(default=timezone.now)
    tentativas = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = _("notificação")
        verbose_name_plural = _("notificações")
        indexes = [models.Index(fields=["destinatario", "organizacao", "criada_em"])]

    def __str__(self):
        return f"{self.tipo} → {self.destinatario_id}"


class Preferencia(models.Model):
    """What a member does not want to be told about in this organization; everything else comes."""

    membro = models.OneToOneField(Membro, on_delete=models.CASCADE, related_name="preferencia_de_notificacoes")
    desligados = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = _("preferência de notificações")
        verbose_name_plural = _("preferências de notificações")
