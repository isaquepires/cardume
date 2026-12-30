"""The organization's working hours, for the automations that wait only while people are at work."""

from datetime import datetime, time, timedelta

from django.utils import timezone

from .models import Automacao, HorarioDeTrabalho

PADRAO = {"dias": [0, 1, 2, 3, 4], "inicio": time(9), "fim": time(18)}


def da_organizacao(organizacao):
    """The organization's hours, or Monday to Friday from 9 to 18 (not saved) while it has not set them."""
    return HorarioDeTrabalho.objects.filter(organizacao=organizacao).first() or HorarioDeTrabalho(organizacao=organizacao, **PADRAO)


def executar_em(regra, agora):
    """When a run asked for now is due: after the rule's wait, counted around the clock or in working time."""
    if regra.contagem == Automacao.Contagem.CORRIDA:
        return agora + timedelta(minutes=regra.atraso_em_minutos)
    horario = da_organizacao(regra.organizacao)
    # the clock on the wall, so a change to daylight saving time does not shift the hours
    momento = _abrir(timezone.make_naive(agora), horario)
    if regra.contagem == Automacao.Contagem.DIAS_UTEIS:
        momento = _mais_dias(momento, regra.atraso_em_minutos // (60 * 24), horario)
    else:
        momento = _mais_minutos(momento, regra.atraso_em_minutos, horario)
    return max(timezone.make_aware(momento), agora)


def _abrir(momento, horario):
    """The moment itself, when people are at work, or the next one when they start."""
    if momento.weekday() in horario.dias and momento.time() < horario.fim:
        return max(momento, datetime.combine(momento, horario.inicio))
    return datetime.combine(_proximo_dia(momento, horario), horario.inicio)


def _proximo_dia(momento, horario):
    dia = momento + timedelta(days=1)
    while dia.weekday() not in horario.dias:
        dia += timedelta(days=1)
    return dia


def _mais_dias(momento, dias, horario):
    semanas, dias = divmod(dias, len(horario.dias))
    momento += timedelta(weeks=semanas)
    for _dia in range(dias):
        momento = _proximo_dia(momento, horario)
    return momento


def _mais_minutos(momento, minutos, horario):
    if not minutos:
        return momento
    falta = timedelta(minutes=minutos)
    semana = (datetime.combine(momento, horario.fim) - datetime.combine(momento, horario.inicio)) * len(horario.dias)
    # whole weeks at once; a wait that ends when people leave ends that day, not the next morning
    semanas = (minutos - 1) // int(semana.total_seconds() // 60)
    momento, falta = momento + timedelta(weeks=semanas), falta - semana * semanas
    while falta > (resta := datetime.combine(momento, horario.fim) - momento):
        falta -= resta
        momento = datetime.combine(_proximo_dia(momento, horario), horario.inicio)
    return momento + falta
