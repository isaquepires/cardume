"""Making a task repeat, and creating its next occurrence when it is completed."""

import logging

from django.db import transaction
from django.utils import timezone

from modulos import ligado
from organizacoes.models import Membro
from trabalho import servicos as trabalho
from trabalho.models import Card

from .models import Recorrencia

logger = logging.getLogger(__name__)


def repetir(tarefa, unidade, intervalo, termina_em=None):
    """Makes the open task repeat, or changes how it repeats. The series counts from the task's due date, or from
    today when it has none."""
    regra, _criada = Recorrencia.objects.update_or_create(
        tarefa=tarefa,
        defaults={
            "organizacao_id": tarefa.organizacao_id,
            "unidade": unidade,
            "intervalo": intervalo,
            "termina_em": termina_em,
            "inicio": tarefa.prazo or timezone.localdate(),
        },
    )
    return regra


def parar(tarefa):
    """The task stops repeating; the occurrences already created stay."""
    Recorrencia.objects.filter(tarefa=tarefa).delete()


@transaction.atomic
def criar_a_proxima(regra, autor):
    """Creates the next occurrence of the rule's task, which was just completed, and moves the rule to it. The series
    ends, and the rule goes, after its last date or when the task's card is no longer active. Returns the new task,
    or None when the series ended."""
    tarefa = regra.tarefa
    card = tarefa.card
    quando = regra.proxima(tarefa.prazo or regra.inicio, timezone.localdate())
    if (card is not None and card.status != Card.Status.ATIVO) or (regra.termina_em and quando > regra.termina_em):
        regra.delete()
        return None
    responsavel = tarefa.responsavel
    if responsavel and not Membro.objects.filter(organizacao_id=tarefa.organizacao_id, usuario=responsavel).exists():
        responsavel = None
    nova = trabalho.criar_tarefa(
        tarefa.organizacao,
        tarefa.titulo,
        # the series belongs to whoever created it: a private task stays visible to them
        tarefa.criada_por or autor,
        card=card,
        responsavel=responsavel,
        prazo=quando,
        prioridade=tarefa.prioridade,
        descricao=tarefa.descricao,
        privada=tarefa.privada,
        grupo=tarefa.grupo,
        tags=list(tarefa.tags.all()),
        marco=tarefa.marco,
    )
    regra.tarefa, regra.anterior = nova, tarefa
    regra.save(update_fields=["tarefa", "anterior", "alterada_em"])
    return nova


def tarefa_concluida(sender, tarefa, autor, **kwargs):
    """Receives the core's signal, after the completion is committed. Never raises: a failure here must not undo or
    break what the person did."""
    regra = Recorrencia.objects.filter(tarefa=tarefa).select_related("tarefa__card", "tarefa__organizacao").first()
    if regra is None or not ligado(regra.tarefa.organizacao, "recorrencia"):
        return
    try:
        criar_a_proxima(regra, autor)
    except Exception:
        logger.exception("Could not create the next occurrence of task %s", tarefa.pk)


def preparar_tarefas(tarefas):
    """Sets on each task `repeticao` (its rule, if it repeats) and `repeticao_seguinte` (the occurrence created when it
    was completed, if any)."""
    ids = [tarefa.pk for tarefa in tarefas]
    regras = {regra.tarefa_id: regra for regra in Recorrencia.objects.filter(tarefa_id__in=ids)}
    seguintes = {
        regra.anterior_id: regra.tarefa
        for regra in Recorrencia.objects.filter(anterior_id__in=ids).select_related("tarefa")
    }
    for tarefa in tarefas:
        tarefa.repeticao = regras.get(tarefa.pk)
        tarefa.repeticao_seguinte = seguintes.get(tarefa.pk)


def pode_mudar(membro, tarefa):
    """Who may make a task repeat: whoever may manage tasks, its assignee and its creator."""
    usuario = membro.usuario_id
    return membro.pode("tarefas.gerenciar") or usuario in (tarefa.responsavel_id, tarefa.criada_por_id)
