"""Sending the deliveries: signing them, the POST, and the new attempts the worker makes when one fails."""

import hashlib
import hmac
import http.client
import json
import logging
import time
import urllib.error
import urllib.request
from datetime import timedelta

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.translation import gettext as _

from modulos.registro import ligado
from organizacoes import auditoria

from . import destino
from .models import TESTE, Entrega, Webhook

logger = logging.getLogger(__name__)

TEMPO_LIMITE = 10
# the wait after each failed attempt; after the last one, the delivery has failed (about two days in all)
ESPERAS = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
    timedelta(hours=6),
    timedelta(hours=12),
    timedelta(hours=24),
)
MAXIMO_DE_TENTATIVAS = len(ESPERAS) + 1
# a webhook whose deliveries keep failing to the end is turned off, so a system gone for good stops being called
FALHAS_PARA_DESLIGAR = 5
# a delivery being sent is kept from the other workers for this long
RESERVA = timedelta(minutes=2)
# how long one run of the worker keeps sending before leaving the rest for the next
TEMPO_POR_RODADA = 25
DIAS_DE_HISTORICO = 30


def assinatura(segredo, momento, corpo):
    """The X-Cardume-Assinatura header: the moment and the HMAC-SHA256 of "moment.body" with the webhook's secret.
    The moment lets the other system refuse an old delivery sent again by someone who caught it."""
    resumo = hmac.new(segredo.encode(), f"{momento}.".encode() + corpo, hashlib.sha256).hexdigest()
    return f"t={momento},v1={resumo}"


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    # a redirect could lead to an address the check refused: it counts as a failure
    def redirect_request(self, *args, **kwargs):
        return None


class _Conexao(http.client.HTTPSConnection):
    # connects to the address the check approved; the certificate is still checked against the name
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = destino.conectar


class _Https(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_Conexao, req, context=self._context)


# no proxy from the environment: the check must see the address the delivery really connects to
_abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Https, _SemRedirecionar)


def postar(webhook, entrega):
    """Sends the delivery once. Returns (status, error): the HTTP status or None, and what went wrong, if anything."""
    corpo = json.dumps(entrega.corpo, cls=DjangoJSONEncoder, ensure_ascii=False, separators=(",", ":")).encode()
    try:
        destino.verificar(webhook.url)
    except destino.DestinoRecusado as recusa:
        return None, str(recusa)
    pedido = urllib.request.Request(
        webhook.url,
        data=corpo,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "Cardume-Webhooks/1",
            "X-Cardume-Evento": entrega.evento,
            "X-Cardume-Entrega": str(entrega.codigo),
            "X-Cardume-Assinatura": assinatura(webhook.segredo, int(time.time()), corpo),
        },
    )
    try:
        with _abridor.open(pedido, timeout=TEMPO_LIMITE) as resposta:
            return resposta.status, ""
    except urllib.error.HTTPError as erro:
        return erro.code, _("O sistema respondeu %(status)s.") % {"status": erro.code}
    except (urllib.error.URLError, OSError, ValueError) as erro:
        motivo = getattr(erro, "reason", erro)
        return None, str(motivo)[:300] or erro.__class__.__name__


def tentar(entrega):
    """One attempt at the delivery, and what follows from it: done, another attempt later, or failed for good."""
    webhook = entrega.webhook
    if not webhook.ativo or not ligado(webhook.organizacao, "webhooks"):
        return _terminar(entrega, Entrega.Situacao.FALHOU, erro=_("O webhook ou o módulo foi desligado."))
    status, erro = postar(webhook, entrega)
    agora = timezone.now()
    entrega.tentativas += 1
    entrega.ultima_tentativa_em = agora
    entrega.ultimo_status = status
    if status is not None and 200 <= status < 300:
        if webhook.falhas_seguidas:
            Webhook.objects.filter(pk=webhook.pk).update(falhas_seguidas=0)
        return _terminar(entrega, Entrega.Situacao.ENTREGUE)
    if entrega.tentativas < MAXIMO_DE_TENTATIVAS and entrega.evento != TESTE:
        entrega.ultimo_erro = erro[:300]
        entrega.proxima_tentativa_em = agora + ESPERAS[entrega.tentativas - 1]
        entrega.save()
        return entrega
    _terminar(entrega, Entrega.Situacao.FALHOU, erro=erro)
    if entrega.evento != TESTE:
        _contar_falha(webhook)
    return entrega


def _terminar(entrega, situacao, erro=""):
    entrega.situacao = situacao
    entrega.ultimo_erro = erro[:300]
    entrega.proxima_tentativa_em = None
    entrega.save()
    return entrega


def _contar_falha(webhook):
    Webhook.objects.filter(pk=webhook.pk).update(falhas_seguidas=F("falhas_seguidas") + 1)
    webhook.refresh_from_db(fields=["falhas_seguidas", "ativo"])
    if webhook.ativo and webhook.falhas_seguidas >= FALHAS_PARA_DESLIGAR:
        desligar(webhook, Webhook.Motivo.FALHAS)
        auditoria.registrar(webhook.organizacao, "webhook_desligado", None, webhook=webhook.nome)


def desligar(webhook, motivo=""):
    """Turns the webhook off; what was still waiting to go out fails, so turning it back on sends only what is new."""
    webhook.ativo = False
    webhook.motivo = motivo
    webhook.save(update_fields=["ativo", "motivo"])
    webhook.entregas.filter(situacao=Entrega.Situacao.PENDENTE).update(
        situacao=Entrega.Situacao.FALHOU, proxima_tentativa_em=None, ultimo_erro=_("O webhook foi desligado.")
    )


def enviar_pendentes():
    """For the worker: sends the deliveries whose time has come, one at a time, until none is left or the round's time
    is up, then clears the old history. Several workers may run side by side: each delivery is taken by one."""
    inicio = time.monotonic()
    enviadas = 0
    while time.monotonic() - inicio < TEMPO_POR_RODADA:
        with transaction.atomic():
            entrega = (
                Entrega.objects.select_for_update(skip_locked=True, of=("self",))
                .select_related("webhook__organizacao__plano")
                .filter(situacao=Entrega.Situacao.PENDENTE, proxima_tentativa_em__lte=timezone.now())
                .order_by("proxima_tentativa_em", "pk")
                .first()
            )
            if entrega is None:
                break
            Entrega.objects.filter(pk=entrega.pk).update(proxima_tentativa_em=timezone.now() + RESERVA)
        try:
            tentar(entrega)
        except Exception:
            # one broken delivery must not stop the others; it is tried again when the reserve runs out
            logger.exception("Webhook delivery %s failed", entrega.pk)
        enviadas += 1
    Entrega.objects.filter(criada_em__lt=timezone.now() - timedelta(days=DIAS_DE_HISTORICO)).delete()
    return enviadas
