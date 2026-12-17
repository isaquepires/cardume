from django import template
from django.utils import timezone
from django.utils.translation import gettext as _

from horas import folha, servicos
from horas.forms import CronometroForm, PrevisaoForm, RegistroForm
from horas.models import Cronometro

register = template.Library()


@register.filter
def horas(minutos):
    """Minutes to read: "2h 30min", "2h", "45min"."""
    if minutos is None:
        return "—"
    horas, resto = divmod(int(minutos), 60)
    if not horas:
        return _("%(m)smin") % {"m": resto}
    if not resto:
        return _("%(h)sh") % {"h": horas}
    return _("%(h)sh %(m)smin") % {"h": horas, "m": resto}


@register.filter
def relogio(minutos):
    """Minutes as a clock, for the timesheet's cells: "2:30"; nothing for zero."""
    if not minutos:
        return ""
    horas, resto = divmod(int(minutos), 60)
    return f"{horas}:{resto:02d}"


@register.filter
def ligado_ha(cronometro):
    """The whole minutes a timer has been running."""
    return int((timezone.now() - cronometro.inicio).total_seconds() // 60)


@register.simple_tag
def horas_do_card(membro, card, vinculos):
    """What the card page's panel shows, or None when the module is off in the card's flows or the member may
    neither see nor record hours."""
    if not (membro.pode("horas.ver") or membro.pode("horas.registrar")) or not servicos.disponivel_no_card(vinculos):
        return None
    dados = folha.do_card(card, membro, limite=3)
    for registro in dados.registros:
        registro.pode_corrigir = servicos.pode_corrigir(membro, registro)
    return {
        "dados": dados,
        "cronometro": Cronometro.objects.select_related("card").filter(membro=membro).first(),
        "form": RegistroForm(auto_id="horas-%s"),
        "form_do_cronometro": CronometroForm(auto_id="cronometro-%s"),
        "form_de_previstas": PrevisaoForm(auto_id="previstas-%s", initial={"previstas": dados.previstas}),
        "pode_registrar": membro.pode("horas.registrar"),
        "pode_prever": servicos.pode_prever(membro),
    }


@register.simple_tag
def horas_do_painel(membro):
    """The member's timer and hours today and this week, for the dashboard."""
    if not membro.pode("horas.registrar"):
        return None
    hoje, semana = folha.da_semana(membro)
    cronometro = Cronometro.objects.select_related("card").filter(membro=membro).first()
    return {"hoje": hoje, "semana": semana, "cronometro": cronometro}
