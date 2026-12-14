from datetime import timedelta

from django import template
from django.utils import timezone
from django.utils.formats import date_format, time_format
from django.utils.translation import gettext as _

from agenda import servicos
from agenda.models import Compromisso

register = template.Library()


@register.simple_tag
def compromissos_do_card(membro, card):
    """The card's events the member sees: what is still ahead, and what happened in the last month."""
    desde = timezone.now() - timedelta(days=30)
    return list(Compromisso.objects.visiveis_para(membro).filter(card=card, fim__gte=desde))


@register.simple_tag
def proximos_compromissos(membro, dias=7):
    """The events the member created or takes part in, from now to a few days ahead."""
    agora = timezone.now()
    compromissos = Compromisso.objects.visiveis_para(membro).entre(agora, agora + timedelta(days=dias))
    return list(servicos.meus(compromissos, membro.usuario)[:8])


@register.filter
def ja_passou(compromisso):
    return compromisso.fim <= timezone.now()


def _dia(dia):
    return f"{date_format(dia, 'l')}, {date_format(dia, 'SHORT_DATE_FORMAT')}"


@register.simple_tag
def quando(compromisso):
    """When the event happens, in words: "Monday, 12/14/2026, from 10:00 to 11:00"."""
    inicio = timezone.localtime(compromisso.inicio)
    if compromisso.dia_inteiro:
        ultimo = timezone.localtime(compromisso.fim - timedelta(microseconds=1)).date()
        if ultimo == inicio.date():
            return _("%(dia)s, o dia todo") % {"dia": _dia(inicio.date())}
        return _("De %(de)s a %(ate)s, o dia todo") % {"de": _dia(inicio.date()), "ate": _dia(ultimo)}
    fim = timezone.localtime(compromisso.fim)
    horas = {"inicio": time_format(inicio, "TIME_FORMAT"), "fim": time_format(fim, "TIME_FORMAT")}
    if fim.date() == inicio.date():
        return _("%(dia)s, das %(inicio)s às %(fim)s") % {"dia": _dia(inicio.date()), **horas}
    return _("De %(de)s, às %(inicio)s, a %(ate)s, às %(fim)s") % {"de": _dia(inicio.date()), "ate": _dia(fim.date()), **horas}
