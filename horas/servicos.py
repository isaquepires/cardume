"""Recording time on cards: the entries, the hours planned for a card and the timer."""

import re

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from modulos.registro import fluxos_com_o_modulo_desligado

from .models import MAXIMO_DE_MINUTOS, Cronometro, Previsao, Registro

# the hours planned for a card may go well beyond a day
MAXIMO_PREVISTO = 9999 * 60

# words people write for the units, in Portuguese and English, become "h" and "min"
_UNIDADES = ((re.compile(r"horas?|hours?|hrs?"), "h"), (re.compile(r"minutos?|minutes?|mins?"), "min"))
_FORMATOS = (
    # 1:30
    (re.compile(r"(\d{1,4}):([0-5]\d)"), lambda horas, minutos: int(horas) * 60 + int(minutos)),
    # 1h, 1h30, 1h30min, 1h30m
    (re.compile(r"(\d{1,4})h(?:([0-5]?\d)(?:min|m)?)?"), lambda horas, minutos: int(horas) * 60 + int(minutos or 0)),
    # 45min, 45m
    (re.compile(r"(\d{1,6})(?:min|m)"), lambda minutos: int(minutos)),
    # 2, 1,5, 1.5, 1,5h: hours
    (re.compile(r"(\d{1,4}(?:[.,]\d{1,2})?)h?"), lambda horas: round(float(horas.replace(",", ".")) * 60)),
)


def ler_tempo(texto, maximo=MAXIMO_DE_MINUTOS):
    """The minutes in what a person typed: "1h30", "1:30", "45min", "1,5" or "2" (a bare number is hours)."""
    limpo = re.sub(r"\s+", "", (texto or "").lower())
    for padrao, unidade in _UNIDADES:
        limpo = padrao.sub(unidade, limpo)
    for padrao, em_minutos in _FORMATOS:
        achado = padrao.fullmatch(limpo)
        if achado:
            total = em_minutos(*achado.groups())
            break
    else:
        raise ValidationError(_("Escreva o tempo como 1h30, 45min ou 1,5."), code="formato")
    if total < 1:
        raise ValidationError(_("O tempo precisa ser de pelo menos 1 minuto."), code="pouco")
    if total > maximo:
        if maximo == MAXIMO_DE_MINUTOS:
            raise ValidationError(_("Um registro vai até 24 horas. Para mais, registre cada dia."), code="muito")
        raise ValidationError(_("Escreva até %(horas)s horas.") % {"horas": maximo // 60}, code="muito")
    return total


def disponivel_no_card(vinculos):
    """Whether time is recorded on a card with these flow links: when the module is on in one of its flows, or when
    the card is in no flow at all."""
    fluxos = {vinculo.fluxo_id for vinculo in vinculos}
    return not fluxos or bool(fluxos - fluxos_com_o_modulo_desligado("horas", fluxos))


def pode_corrigir(membro, registro):
    """Whether the member may change or delete the entry: their own, or anyone's with "horas.gerenciar"."""
    if membro.pode("horas.gerenciar"):
        return True
    return registro.pessoa_id == membro.usuario_id and membro.pode("horas.registrar")


def pode_prever(membro):
    """Whether the member may set the hours planned for the cards they see."""
    return membro.pode("cards.editar") and membro.pode("horas.ver")


def _conferir(dia, minutos):
    if dia > timezone.localdate():
        raise ValidationError(_("O dia não pode estar no futuro."))
    if not 1 <= minutos <= MAXIMO_DE_MINUTOS:
        raise ValidationError(_("Um registro vai de 1 minuto a 24 horas."))


def registrar(card, pessoa, dia, minutos, descricao=""):
    """Records time the person spent on the card on that day."""
    _conferir(dia, minutos)
    return Registro.objects.create(
        organizacao_id=card.organizacao_id, card=card, pessoa=pessoa, dia=dia, minutos=minutos,
        descricao=descricao.strip(),
    )


def corrigir(registro, por, dia, minutos, descricao=""):
    """Changes an entry. When it is someone else's, the entry says who corrected it and when."""
    _conferir(dia, minutos)
    registro.dia, registro.minutos, registro.descricao = dia, minutos, descricao.strip()
    if por.pk != registro.pessoa_id:
        registro.corrigido_por, registro.corrigido_em = por, timezone.now()
    registro.save()
    return registro


def apagar(registro):
    registro.delete()


def prever(card, minutos, por):
    """Sets the hours planned for the card; `None` takes them away."""
    if minutos is None:
        Previsao.objects.filter(card=card).delete()
        return None
    if not 1 <= minutos <= MAXIMO_PREVISTO:
        raise ValidationError(_("Escreva até %(horas)s horas.") % {"horas": MAXIMO_PREVISTO // 60})
    previsao, _criada = Previsao.objects.update_or_create(card=card, defaults={"minutos": minutos, "alterada_por": por})
    return previsao


def copiar_card(card, copia, membro, *, prazos=False):
    """The copy of a card starts with the same planned hours, and none recorded."""
    previsao = Previsao.objects.filter(card=card).first()
    if previsao is not None and pode_prever(membro):
        prever(copia, previsao.minutos, membro.usuario)


# The timer


@transaction.atomic
def iniciar(membro, card, descricao=""):
    """Starts the member's timer on the card. A timer running on another card stops first and records its time,
    and the entry it made is returned; on the same card, the timer goes on as it was."""
    atual = Cronometro.objects.select_for_update().filter(membro=membro).first()
    if atual is not None and atual.card_id == card.pk:
        return None
    anterior = parar(membro)
    Cronometro.objects.create(membro=membro, card=card, descricao=descricao.strip(), inicio=timezone.now())
    return anterior


@transaction.atomic
def parar(membro, agora=None):
    """Stops the member's timer and records its time, on the day it started and up to a day's worth. Returns the
    entry, or None when no timer was running or it ran for less than a minute."""
    cronometro = Cronometro.objects.select_for_update().select_related("card").filter(membro=membro).first()
    if cronometro is None:
        return None
    cronometro.delete()
    segundos = ((agora or timezone.now()) - cronometro.inicio).total_seconds()
    minutos = min(round(segundos / 60), MAXIMO_DE_MINUTOS)
    if minutos < 1:
        return None
    return Registro.objects.create(
        organizacao_id=cronometro.card.organizacao_id,
        card=cronometro.card,
        pessoa_id=membro.usuario_id,
        dia=timezone.localdate(cronometro.inicio),
        minutos=minutos,
        descricao=cronometro.descricao,
    )


def descartar(membro):
    """Stops the member's timer without recording anything."""
    Cronometro.objects.filter(membro=membro).delete()


def dados_pessoais(usuario, organizacoes):
    """The time the person recorded, and their running timers."""
    registros = (
        Registro.objects.filter(organizacao_id__in=organizacoes, pessoa=usuario)
        .select_related("organizacao", "card")
        .order_by("organizacao__slug", "dia", "pk")
    )
    cronometros = Cronometro.objects.filter(membro__usuario=usuario, membro__organizacao_id__in=organizacoes).select_related(
        "membro__organizacao", "card"
    )
    return {
        "registros": [
            {
                "organizacao": registro.organizacao.slug,
                "card": registro.card.numero,
                "dia": registro.dia.isoformat(),
                "minutos": registro.minutos,
                "descricao": registro.descricao,
            }
            for registro in registros
        ],
        "cronometros": [
            {
                "organizacao": cronometro.membro.organizacao.slug,
                "card": cronometro.card.numero,
                "inicio": cronometro.inicio.isoformat(),
                "descricao": cronometro.descricao,
            }
            for cronometro in cronometros
        ],
    }
