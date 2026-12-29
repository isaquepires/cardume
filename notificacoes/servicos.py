"""Email notifications. The core's domain signals and the modules' `aviso` signal put notifications in a queue; the
worker sends each person, a short while later, one email with everything that happened in an organization, written
in their language and with the organization's words, leaving out what they can no longer see or no longer want."""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import F, Min
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.module_loading import import_string
from django.utils.text import Truncator
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, gettext_noop, ngettext

from modulos.registro import Aviso, ligado, ligados
from organizacoes import vocabulario
from organizacoes.dominios import endereco
from organizacoes.models import Membro
from trabalho.models import Card, Tarefa
from trabalho.servicos import automacao_atual

from .models import Notificacao, Preferencia

logger = logging.getLogger("cardume.notificacoes")

# how long a notification waits for others to go in the same email
JANELA = timedelta(minutes=2)
# a notification whose email keeps failing (a bad address, the mail server down) is dropped after this many tries
TENTATIVAS = 5

TAREFA, LIDER, EQUIPE, COMENTARIO, MEUS_CARDS = "tarefa", "lider", "equipe", "comentario", "meus_cards"

# what the core tells people about; modules add theirs (Modulo.avisos)
DO_NUCLEO = (
    Aviso(
        TAREFA,
        gettext_lazy("Quando alguém me dá uma tarefa"),
        gettext_noop("%(autor)s deu a você a tarefa “%(tarefa)s”."),
    ),
    Aviso(
        LIDER,
        gettext_lazy("Quando alguém me faz líder de um card"),
        gettext_noop("%(autor)s fez de você líder do card #%(numero)s “%(card)s”."),
    ),
    Aviso(
        EQUIPE,
        gettext_lazy("Quando alguém me inclui na equipe de um card"),
        gettext_noop("%(autor)s incluiu você na equipe do card #%(numero)s “%(card)s”."),
    ),
    Aviso(
        COMENTARIO,
        gettext_lazy("Comentários nos cards de que participo (como líder, na equipe ou porque criei)"),
        gettext_noop("%(autor)s comentou no card #%(numero)s “%(card)s”:"),
    ),
    Aviso(
        MEUS_CARDS,
        gettext_lazy("Mudanças de coluna e de status nos cards que lidero"),
        gettext_noop("%(autor)s moveu o card #%(numero)s “%(card)s” para %(coluna)s."),
    ),
)
MUDOU_O_STATUS = gettext_noop("%(autor)s mudou o status do card #%(numero)s “%(card)s” para %(status)s.")


def tipos(organizacao):
    """What the organization's people may be told about: the core's notices and those of its modules turned on."""
    return [*DO_NUCLEO, *(aviso for modulo in ligados(organizacao) for aviso in modulo.avisos)]


def desligados(membro):
    preferencia = getattr(membro, "preferencia_de_notificacoes", None)
    return set(preferencia.desligados) if preferencia is not None else set()


def escolher(membro, codigos_ligados):
    """Saves what the member wants: the notices of `tipos` left out of `codigos_ligados` are turned off. Notices of
    modules turned off now keep their choice, for when the module comes back."""
    oferecidos = {aviso.codigo for aviso in tipos(membro.organizacao)}
    preferencia, _criada = Preferencia.objects.get_or_create(membro=membro)
    fora = (set(preferencia.desligados) - oferecidos) | (oferecidos - set(codigos_ligados))
    preferencia.desligados = sorted(fora)
    preferencia.save(update_fields=["desligados"])


# Queueing


def notificar(organizacao, destinatarios, tipo, autor, permissao="", **campos):
    """Queues the notice for each of these people who is a member and wants it, leaving out whoever did it and those
    without `permissao`, when there is one."""
    if not ligado(organizacao, "notificacoes"):
        return 0
    ids = {pessoa.pk for pessoa in destinatarios if pessoa is not None}
    if autor is not None:
        ids.discard(autor.pk)
    if not ids:
        return 0
    dados = dict(campos.pop("dados", None) or {})
    if autor is None and automacao_atual():
        dados["automacao"] = automacao_atual()
    membros = Membro.objects.filter(organizacao=organizacao, usuario_id__in=ids).select_related(
        "organizacao", "perfil", "preferencia_de_notificacoes"
    )
    fila = [
        Notificacao(
            organizacao=organizacao, destinatario_id=membro.usuario_id, tipo=tipo, autor=autor, dados=dados, **campos
        )
        for membro in membros
        if tipo not in desligados(membro) and (not permissao or membro.pode(permissao))
    ]
    Notificacao.objects.bulk_create(fila)
    return len(fila)


def tarefa_criada(sender, tarefa, autor, **kwargs):
    if tarefa.responsavel_id:
        notificar(tarefa.organizacao, [tarefa.responsavel], TAREFA, autor, tarefa=tarefa, card=tarefa.card)


def tarefa_editada(sender, tarefa, campos, autor, **kwargs):
    # a task that changes hands is news only to whoever gets it
    if "responsavel" in campos and tarefa.responsavel_id and not tarefa.concluida:
        notificar(tarefa.organizacao, [tarefa.responsavel], TAREFA, autor, tarefa=tarefa, card=tarefa.card)


def card_editado(sender, card, campos, antes, autor, **kwargs):
    if "lider" in campos and card.lider_id:
        notificar(card.organizacao, [card.lider], LIDER, autor, card=card)
    if "equipe" in campos:
        novos = card.equipe.exclude(pk__in=antes.get("equipe") or ())
        notificar(card.organizacao, list(novos), EQUIPE, autor, card=card)


def card_comentado(sender, card, comentario, autor, **kwargs):
    participantes = [card.lider, card.criado_por, *card.equipe.all()]
    notificar(card.organizacao, participantes, COMENTARIO, autor, card=card, comentario=comentario)


def card_entrou_na_coluna(sender, card, vinculo, de_coluna, autor, **kwargs):
    # only moves: a card entering a flow is the flow's news, not its lead's
    if de_coluna is not None and card.lider_id:
        notificar(card.organizacao, [card.lider], MEUS_CARDS, autor, card=card, dados={"coluna": vinculo.coluna.nome})


def status_alterado(sender, card, de, para, autor, **kwargs):
    if card.lider_id:
        notificar(card.organizacao, [card.lider], MEUS_CARDS, autor, card=card, dados={"status": para})


def aviso(
    sender, organizacao, destinatarios, tipo, autor=None, caminho="", permissao="", card=None, dados=None, **kwargs
):
    """A module's notice (trabalho.sinais.aviso)."""
    if tipo in {aviso.codigo for modulo in ligados(organizacao) for aviso in modulo.avisos}:
        notificar(organizacao, destinatarios, tipo, autor, permissao, caminho=caminho, card=card, dados=dados)


# Sending


def _autor(notificacao):
    if notificacao.autor is not None:
        return notificacao.autor.nome_de_exibicao
    if notificacao.dados.get("automacao"):
        return _("A automação “%(nome)s”") % {"nome": notificacao.dados["automacao"]}
    return _("Alguém")


def _linha(notificacao, membro, avisos):
    """The notification's line of the email, as {texto, trecho, endereco}; None when the person can no longer see
    what it is about, or it no longer applies."""
    slug = notificacao.organizacao.slug
    card, tarefa = notificacao.card, notificacao.tarefa
    if card is not None and not Card.objects.visiveis_para(membro).filter(pk=card.pk).exists():
        return None
    if tarefa is not None and (tarefa.concluida or not Tarefa.objects.visiveis_para(membro).filter(pk=tarefa.pk).exists()):
        return None
    aviso = avisos.get(notificacao.tipo)
    if aviso is None:
        return None
    frase = aviso.frase
    try:
        valores = dict(notificacao.dados)
        if aviso.valores:
            valores = import_string(aviso.valores)(valores)
        valores["autor"] = _autor(notificacao)
        if card is not None:
            valores.update(numero=card.numero, card=card.titulo)
        if tarefa is not None:
            valores["tarefa"] = tarefa.titulo
        if notificacao.tipo == MEUS_CARDS and "status" in notificacao.dados:
            frase = MUDOU_O_STATUS
            valores["status"] = Card.Status(notificacao.dados["status"]).label.lower()
        texto = _(frase) % valores
    except (KeyError, ValueError, TypeError):  # a notice queued before its module changed what it sends
        logger.warning("[WARN] notice %s does not fit its sentence", notificacao.tipo)
        return None
    if notificacao.caminho:
        caminho = notificacao.caminho
    elif card is not None:
        caminho = reverse("trabalho:card", args=[slug, card.numero])
    else:
        caminho = reverse("trabalho:tarefas", args=[slug])
    trecho = ""
    if notificacao.comentario is not None:
        trecho = Truncator(notificacao.comentario.texto).chars(300)
    return {"texto": texto, "trecho": trecho, "endereco": endereco(notificacao.organizacao, caminho)}


def _enviar(organizacao_id, destinatario_id):
    """Sends the person one email with the organization's pending notifications. Returns whether one went out."""
    fila = list(
        Notificacao.objects.filter(organizacao_id=organizacao_id, destinatario_id=destinatario_id)
        .select_related("organizacao", "destinatario", "autor", "card", "tarefa", "comentario")
        .order_by("criada_em", "pk")
    )
    if not fila:
        return False
    ids = [notificacao.pk for notificacao in fila]
    organizacao, usuario = fila[0].organizacao, fila[0].destinatario
    membro = (
        Membro.objects.filter(organizacao=organizacao, usuario=usuario)
        .select_related("organizacao", "perfil", "preferencia_de_notificacoes")
        .first()
    )
    if membro is None or not usuario.is_active or not ligado(organizacao, "notificacoes"):
        Notificacao.objects.filter(pk__in=ids).delete()
        return False
    fora = desligados(membro)
    with translation.override(usuario.idioma or settings.LANGUAGE_CODE), vocabulario.ativar(organizacao):
        avisos = {aviso.codigo: aviso for aviso in tipos(organizacao)}
        linhas = [
            linha
            for notificacao in fila
            if notificacao.tipo not in fora and (linha := _linha(notificacao, membro, avisos)) is not None
        ]
        if linhas:
            if len(linhas) == 1:
                assunto = Truncator(linhas[0]["texto"]).chars(150)
            else:
                assunto = ngettext(
                    "%(total)s novidade em %(organizacao)s", "%(total)s novidades em %(organizacao)s", len(linhas)
                ) % {"total": len(linhas), "organizacao": organizacao.nome}
            corpo = render_to_string(
                "notificacoes/email/resumo.txt",
                {
                    "usuario": usuario,
                    "organizacao": organizacao,
                    "linhas": linhas,
                    "preferencias": endereco(organizacao, reverse("notificacoes:preferencias", args=[organizacao.slug])),
                },
            )
    if not linhas:
        Notificacao.objects.filter(pk__in=ids).delete()
        return False
    try:
        send_mail(assunto, corpo, None, [usuario.email])
    except Exception:
        logger.exception("[ERROR] could not send the notifications of organization %s", organizacao_id)
        Notificacao.objects.filter(pk__in=ids, tentativas__gte=TENTATIVAS - 1).delete()
        Notificacao.objects.filter(pk__in=ids).update(tentativas=F("tentativas") + 1)
        return False
    Notificacao.objects.filter(pk__in=ids).delete()
    return True


def enviar_pendentes():
    """Run by the worker: one email for each person and organization whose oldest notification has waited JANELA."""
    limite = timezone.now() - JANELA
    grupos = (
        Notificacao.objects.values("organizacao_id", "destinatario_id")
        .annotate(primeira=Min("criada_em"))
        .filter(primeira__lte=limite)
        .order_by()
    )
    return sum(_enviar(grupo["organizacao_id"], grupo["destinatario_id"]) for grupo in list(grupos))


def dados_pessoais(usuario, organizacoes):
    """What the person turned off in each organization, and how many notifications are waiting to go to them."""
    preferencias = Preferencia.objects.filter(membro__usuario=usuario).select_related("membro__organizacao")
    return {
        "desligados": [
            {"organizacao": preferencia.membro.organizacao.slug, "avisos": preferencia.desligados}
            for preferencia in preferencias
            if preferencia.desligados
        ],
        "esperando_envio": Notificacao.objects.filter(destinatario=usuario).count(),
    }
