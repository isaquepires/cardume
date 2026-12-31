"""Creating, changing and deleting events, and the member's secret calendar address."""

from datetime import datetime

from django.db import transaction
from django.db.models import Case, F, Q, Value, When
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from modulos.busca import Achado, filtro, grupo, trecho
from trabalho import servicos as trabalho
from trabalho import sinais

from .models import Assinatura, Compromisso, nova_chave

# the timeline keeps the interface's own word, and shows it in each reader's language
AGENDA = gettext_noop("Agenda")


def buscar(membro, texto, limite):
    """What the organization's search finds among the events: the next ones first, then the past ones, the latest
    first."""
    from .templatetags.agenda import quando

    if not membro.pode("agenda.ver"):
        return
    slug, por_vir = membro.organizacao.slug, Q(fim__gt=timezone.now())
    compromissos = (
        Compromisso.objects.visiveis_para(membro)
        .filter(filtro(texto, "titulo", "local", "descricao"))
        .annotate(passou=Case(When(por_vir, then=Value(0)), default=Value(1)), proximo=Case(When(por_vir, then=F("inicio"))))
        .order_by("passou", "proximo", "-inicio")
    )
    yield grupo(
        "agenda", _("Agenda"), compromissos, limite,
        lambda compromisso: Achado(
            compromisso.titulo,
            reverse("agenda:compromisso", args=[slug, compromisso.pk]),
            onde=", ".join(filter(None, (quando(compromisso), compromisso.local))),
            trecho="" if trecho(compromisso.titulo, texto) else trecho(compromisso.descricao, texto),
        ),
    )


def pode_editar(membro, compromisso):
    """Whoever created the event changes it (with "agenda.criar"); others, with "agenda.gerenciar"."""
    if membro.pode("agenda.gerenciar"):
        return True
    return compromisso.criado_por_id == membro.usuario_id and membro.pode("agenda.criar")


@transaction.atomic
def salvar(compromisso, participantes, por):
    """Saves a new or changed event and its participants; the cards it left or joined say so on their timelines."""
    card_antes = None
    ja_participavam = set()
    if compromisso.pk is not None:
        card_antes = Compromisso.objects.filter(pk=compromisso.pk).values_list("card_id", flat=True).first()
        ja_participavam = set(compromisso.participantes.values_list("pk", flat=True))
    else:
        compromisso.criado_por = por
    compromisso.save()
    compromisso.participantes.set(participantes)
    novos = [pessoa for pessoa in participantes if pessoa.pk not in ja_participavam]
    if novos:
        transaction.on_commit(lambda: _avisar(compromisso, novos, por))
    cards = {card_id for card_id in (card_antes, compromisso.card_id) if card_id is not None}
    for card in compromisso.organizacao.cards.filter(pk__in=cards):
        trabalho.registrar_edicao(card, por, [AGENDA])
    return compromisso


def card_sera_apagado(sender, card, **kwargs):
    """The card's events stay on the calendar, on their own. Those of a card not everybody sees become private, or
    everybody would start to see them."""
    if card.secreto or not card.vinculos.exclude(fluxo__privado=True).exists():
        Compromisso.objects.filter(card=card).update(privado=True)


def _avisar(compromisso, pessoas, por):
    """Tells the people just added to the event, through the core's `aviso` signal (the notifications module)."""
    sinais.aviso.send(
        sender=Compromisso,
        organizacao=compromisso.organizacao,
        destinatarios=pessoas,
        tipo="agenda.participante",
        autor=por,
        caminho=reverse("agenda:compromisso", args=[compromisso.organizacao.slug, compromisso.pk]),
        dados={
            "titulo": compromisso.titulo,
            "inicio": compromisso.inicio.isoformat(),
            "fim": compromisso.fim.isoformat(),
            "dia_inteiro": compromisso.dia_inteiro,
        },
    )


def valores_do_aviso(dados):
    """The values of the participant notice's sentence, with the event's time in the reader's language."""
    from .templatetags.agenda import quando

    momento = Compromisso(
        inicio=datetime.fromisoformat(dados["inicio"]),
        fim=datetime.fromisoformat(dados["fim"]),
        dia_inteiro=dados.get("dia_inteiro", False),
    )
    return {"titulo": dados["titulo"], "quando": quando(momento)}


@transaction.atomic
def apagar(compromisso, por):
    card = compromisso.card
    compromisso.delete()
    if card is not None:
        trabalho.registrar_edicao(card, por, [AGENDA])


def meus(compromissos, usuario):
    """Among these events, the ones the person created or takes part in."""
    participa = Compromisso.participantes.through.objects.filter(usuario_id=usuario.pk).values("compromisso_id")
    return compromissos.filter(Q(criado_por_id=usuario.pk) | Q(pk__in=participa))


def assinatura(membro):
    return Assinatura.objects.get_or_create(membro=membro)[0]


def apagar_assinaturas_da_conta_retomada(sender, usuario, **kwargs):
    """Whoever used the account before may follow the calendar by its secret address."""
    Assinatura.objects.filter(membro__usuario=usuario).delete()


def trocar_chave(membro):
    """A new secret address: the old one stops working at once."""
    atual = assinatura(membro)
    atual.chave = nova_chave()
    atual.save(update_fields=["chave"])
    return atual


def dados_pessoais(usuario, organizacoes):
    """The events the person created or takes part in."""
    compromissos = meus(Compromisso.objects.filter(organizacao_id__in=organizacoes), usuario).select_related("organizacao", "card")
    return [
        {
            "organizacao": compromisso.organizacao.slug,
            "titulo": compromisso.titulo,
            "inicio": compromisso.inicio.isoformat(),
            "fim": compromisso.fim.isoformat(),
            "local": compromisso.local,
            "card": compromisso.card.numero if compromisso.card else None,
            "criou": compromisso.criado_por_id == usuario.pk,
        }
        for compromisso in compromissos
    ]
