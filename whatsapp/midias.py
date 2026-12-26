"""Photos, audios and documents people send: the message only brings an id, and the worker fetches the file into the
card's files. WhatsApp keeps it for seven days, so a full quota or a refused token has time to be sorted out."""

import mimetypes
import time
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.template.defaultfilters import filesizeformat
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from arquivos import servicos as arquivos

from . import grafo
from .models import Mensagem

ESPERAS = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
    timedelta(hours=6),
    timedelta(hours=12),
)
PRAZO = timedelta(days=7)
# a file being fetched is kept from the other workers for this long
RESERVA = timedelta(minutes=5)
TEMPO_POR_RODADA = 25
VENCIDA = gettext_noop("O WhatsApp só guarda os arquivos por sete dias, e este não pôde ser baixado antes.")

# the types WhatsApp uses, whose extensions the system's own list may not have
EXTENSOES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "audio/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
    "audio/amr": ".amr",
    "video/mp4": ".mp4",
    "video/3gpp": ".3gp",
}


def baixar_pendentes(conta):
    """Fetches what this number is waiting for. Returns how many files were saved."""
    fim = time.monotonic() + TEMPO_POR_RODADA
    salvas = 0
    while time.monotonic() < fim:
        mensagem = _proxima(conta)
        if mensagem is None:
            break
        salvas += _baixar(conta, mensagem)
    return salvas


def _proxima(conta):
    with transaction.atomic():
        mensagem = (
            Mensagem.objects.select_for_update(skip_locked=True, of=("self",))
            .filter(
                conversa__conta=conta,
                card__isnull=False,
                midia_situacao=Mensagem.Midia.PENDENTE,
                midia_tentar_em__lte=timezone.now(),
            )
            .select_related("card__organizacao__plano")
            .order_by("midia_tentar_em", "pk")
            .first()
        )
        if mensagem is not None:
            mensagem.midia_tentar_em = timezone.now() + RESERVA
            mensagem.save(update_fields=["midia_tentar_em"])
    return mensagem


def _nome(mensagem, tipo):
    if mensagem.midia_nome:
        return mensagem.midia_nome
    tipo = tipo.partition(";")[0].strip().lower()
    quando = timezone.localtime(mensagem.enviada_em)
    return f"whatsapp-{quando:%Y-%m-%d-%H%M%S}{EXTENSOES.get(tipo) or mimetypes.guess_extension(tipo) or ''}"


def _baixar(conta, mensagem):
    maximo = settings.ARQUIVOS_TAMANHO_MAXIMO_MB * arquivos.MB
    try:
        dados, tipo = grafo.baixar(conta, mensagem.midia_id, maximo)
        envio = SimpleUploadedFile(_nome(mensagem, tipo), dados, content_type=tipo)
        with transaction.atomic():
            mensagem.arquivo = arquivos.enviar(mensagem.card.organizacao, envio, None, card=mensagem.card)
            mensagem.midia_situacao, mensagem.midia_erro = Mensagem.Midia.SALVA, ""
            mensagem.save(update_fields=["arquivo", "midia_situacao", "midia_erro"])
    except grafo.GrandeDemais as grande:
        return _desistir(
            mensagem,
            _("O arquivo tem %(tamanho)s e passa do tamanho máximo de %(limite)s. Ele continua no celular de quem mandou.")
            % {"tamanho": filesizeformat(grande.tamanho), "limite": filesizeformat(maximo)},
        )
    except grafo.Recusa as recusa:
        return _tentar_depois(mensagem, recusa.mensagem)
    except ValidationError as erro:  # no room for it
        return _tentar_depois(mensagem, " ".join(erro.messages))
    return 1


def _tentar_depois(mensagem, erro):
    espera = ESPERAS[min(mensagem.midia_tentativas, len(ESPERAS) - 1)]
    mensagem.midia_tentativas += 1
    mensagem.midia_tentar_em = timezone.now() + espera
    if mensagem.midia_tentar_em > mensagem.enviada_em + PRAZO:
        return _desistir(mensagem, _(VENCIDA))
    mensagem.midia_erro = erro[:300]
    mensagem.save(update_fields=["midia_tentativas", "midia_tentar_em", "midia_erro"])
    return 0


def _desistir(mensagem, erro):
    mensagem.midia_situacao, mensagem.midia_erro = Mensagem.Midia.FALHOU, erro[:300]
    mensagem.save(update_fields=["midia_situacao", "midia_erro"])
    return 0
