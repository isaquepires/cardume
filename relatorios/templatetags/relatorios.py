from django import template
from django.utils.formats import number_format
from django.utils.translation import ngettext

register = template.Library()


@register.filter
def duracao(delta):
    """A time span to read: minutes under an hour, hours under two days, days beyond ("3,5 dias")."""
    if delta is None:
        return "—"
    horas = delta.total_seconds() / 3600
    if horas < 1:
        minutos = max(0, round(horas * 60))
        return ngettext("%(n)s minuto", "%(n)s minutos", minutos) % {"n": minutos}
    if horas < 48:
        inteiras = round(horas)
        return ngettext("%(n)s hora", "%(n)s horas", inteiras) % {"n": inteiras}
    dias = horas / 24
    casas = 1 if dias < 10 else 0
    return ngettext("%(n)s dia", "%(n)s dias", round(dias)) % {"n": number_format(round(dias, casas), casas)}
