import secrets
import uuid

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models
from django.utils.translation import gettext_lazy as _

from organizacoes.models import Organizacao
from trabalho.models import Fluxo


def novo_segredo():
    return secrets.token_hex(32)


class Evento(models.TextChoices):
    """What a webhook can be told about. The codes go out in every delivery: they never change."""

    CARD_CRIADO = "card.criado", _("Card criado")
    CARD_EDITADO = "card.editado", _("Card editado")
    CARD_MOVIDO = "card.movido", _("Card entrou num fluxo ou mudou de coluna")
    CARD_SAIU_DO_FLUXO = "card.saiu_do_fluxo", _("Card saiu de um fluxo")
    CARD_STATUS = "card.status", _("Status do card mudou")
    CARD_COMENTADO = "card.comentado", _("Comentário num card")
    CARD_APAGADO = "card.apagado", _("Card apagado")
    TAREFA_CRIADA = "tarefa.criada", _("Tarefa criada")
    TAREFA_EDITADA = "tarefa.editada", _("Tarefa editada")
    TAREFA_CONCLUIDA = "tarefa.concluida", _("Tarefa concluída")
    TAREFA_APAGADA = "tarefa.apagada", _("Tarefa apagada")


# the test delivery sent from the webhook's page
TESTE = "teste"


class Webhook(models.Model):
    """An address of another system that Cardume tells, with a signed POST, when something happens in the
    organization."""

    class Motivo(models.TextChoices):
        NENHUM = "", ""
        FALHAS = "falhas", _("Desligado depois de várias entregas que falharam")

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="webhooks")
    nome = models.CharField(_("nome"), max_length=80)
    url = models.URLField(_("endereço"), max_length=500)
    # signs each delivery (HMAC-SHA256), so the other system knows it came from here
    segredo = models.CharField(max_length=64, default=novo_segredo)
    eventos = models.JSONField(_("eventos"), default=list)
    # only the events of cards in this flow; when the flow is deleted its name stays, and the webhook sends nothing
    # until another one is chosen, instead of starting to send everything
    fluxo = models.ForeignKey(
        Fluxo, verbose_name=_("fluxo"), null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    fluxo_nome = models.CharField(max_length=120, blank=True)
    ativo = models.BooleanField(_("ligado"), default=True)
    motivo = models.CharField(max_length=10, choices=Motivo.choices, blank=True, default="")
    falhas_seguidas = models.PositiveIntegerField(default=0)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome", "pk"]
        verbose_name = _("webhook")

    def __str__(self):
        return self.nome

    @property
    def fluxo_apagado(self):
        return bool(self.fluxo_nome) and self.fluxo_id is None


class Entrega(models.Model):
    """One event sent, or to be sent, to one webhook, with its attempts. The body is taken when the event happens, so
    each new attempt sends the same thing."""

    class Situacao(models.TextChoices):
        PENDENTE = "pendente", _("Pendente")
        ENTREGUE = "entregue", _("Entregue")
        FALHOU = "falhou", _("Falhou")

    webhook = models.ForeignKey(Webhook, on_delete=models.CASCADE, related_name="entregas")
    codigo = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    evento = models.CharField(max_length=40)
    corpo = models.JSONField(encoder=DjangoJSONEncoder)
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.PENDENTE)
    tentativas = models.PositiveSmallIntegerField(default=0)
    proxima_tentativa_em = models.DateTimeField(null=True, blank=True)
    ultima_tentativa_em = models.DateTimeField(null=True, blank=True)
    ultimo_status = models.PositiveSmallIntegerField(null=True, blank=True)
    ultimo_erro = models.CharField(max_length=300, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-criada_em", "-pk"]
        indexes = [models.Index(fields=["situacao", "proxima_tentativa_em"])]

    def __str__(self):
        return f"{self.evento} → {self.webhook}"
