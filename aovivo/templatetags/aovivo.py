from datetime import timedelta

from django import template
from django.conf import settings
from django.utils import timezone

register = template.Library()

# the page's data was read a little before its head is drawn: a change in that moment makes the page look again
MARGEM = timedelta(seconds=3)


@register.simple_tag
def desenhada_desde():
    return (timezone.now() - MARGEM).isoformat()


@register.simple_tag
def segundos_entre_perguntas():
    return max(2, settings.AOVIVO_SEGUNDOS)
