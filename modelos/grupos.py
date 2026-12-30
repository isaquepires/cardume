"""Ready-made groups of tasks: keeping them and putting them on cards."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from organizacoes import auditoria
from trabalho import servicos as trabalho

from .models import GrupoPronto

MAXIMO_DE_TAREFAS = 50
MAXIMO_DE_DIAS = 3650


def conferir(tarefas):
    """The tasks as a group keeps them, leaving out the ones without a title and whatever makes no sense."""
    conferidas = []
    for tarefa in tarefas or []:
        titulo = str(tarefa.get("titulo") or "").strip()[:200]
        if not titulo:
            continue
        dias = tarefa.get("prazo_em_dias")
        conferidas.append(
            {
                "titulo": titulo,
                "do_lider": tarefa.get("do_lider") is True,
                "prazo_em_dias": dias if type(dias) is int and 0 <= dias <= MAXIMO_DE_DIAS else None,
                "marco": tarefa.get("marco") is True,
            }
        )
    return conferidas[:MAXIMO_DE_TAREFAS]


def salvar(organizacao, nome, tarefas, *, por=None, pronto=None):
    pronto = pronto or GrupoPronto(organizacao=organizacao, criado_por=por)
    pronto.nome, pronto.tarefas = nome.strip()[:80], conferir(tarefas)
    if not pronto.nome or not pronto.tarefas:
        raise ValidationError(_("Um grupo pronto precisa de um nome e de pelo menos uma tarefa."))
    pronto.save()
    auditoria.registrar(organizacao, "grupo_pronto_salvo", por, grupo=pronto.nome)
    return pronto


def apagar(pronto, *, por=None):
    pronto.delete()
    auditoria.registrar(pronto.organizacao, "grupo_pronto_apagado", por, grupo=pronto.nome)


@transaction.atomic
def guardar(grupo, *, por=None):
    """Keeps a card's group as a ready-made one, under a name still free. Private tasks stay out: everyone who sets
    flows up reads the ready-made groups."""
    card = grupo.card
    usados = {nome.casefold() for nome in GrupoPronto.objects.filter(organizacao=card.organizacao).values_list("nome", flat=True)}
    nome, numero = grupo.nome, 2
    while nome.casefold() in usados:
        sufixo = f" ({numero})"
        nome, numero = grupo.nome[: 80 - len(sufixo)] + sufixo, numero + 1
    tarefas = [
        {"titulo": tarefa.titulo, "do_lider": tarefa.responsavel_id is not None and tarefa.responsavel_id == card.lider_id, "marco": tarefa.marco}
        for tarefa in grupo.tarefas.filter(privada=False).order_by("pk")
    ]
    return salvar(card.organizacao, nome, tarefas, por=por)


def usar(pronto, card, autor):
    """Puts the group on the card, with the due dates counted from today and the lead's tasks given to them."""
    hoje, com_marcos = timezone.localdate(), card.organizacao.recursos["marcos"]
    return trabalho.criar_grupo_com_tarefas(
        card,
        pronto.nome,
        [
            {
                "titulo": tarefa["titulo"],
                "responsavel": card.lider if tarefa["do_lider"] else None,
                "prazo": hoje + timedelta(days=tarefa["prazo_em_dias"]) if tarefa["prazo_em_dias"] is not None else None,
                "marco": tarefa["marco"] and com_marcos,
            }
            for tarefa in pronto.tarefas
        ],
        autor,
    )
