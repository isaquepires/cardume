"""Notifications. The core's domain signals and the modules' `aviso` signal create them. They show at once in the app,
under the bell, and the worker sends each person, a short while later, one email with everything that happened in an
organization and that they have not seen in the app yet. Both are written in the person's language and with the
organization's words, leaving out what they can no longer see or no longer want."""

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
from trabalho.servicos import automacao_atual, mencionados_que_nao_veem
from trabalho.textos import sem_marcas

from .models import Notificacao, Preferencia

logger = logging.getLogger("cardume.notificacoes")

# how long a notification waits for others to go in the same email
JANELA = timedelta(minutes=2)
# a notification whose email keeps failing (a bad address, the mail server down) is dropped after this many tries
TENTATIVAS = 5
# how long the app keeps a notification, and how many it shows
GUARDAR = timedelta(days=90)
NA_LISTA = 100

TAREFA, LIDER, EQUIPE, MENCAO = "tarefa", "lider", "equipe", "mencao"
COMENTARIO, MEUS_CARDS, COLUNA = "comentario", "meus_cards", "coluna"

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
        MENCAO,
        gettext_lazy("Quando alguém me chama com @ num comentário"),
        gettext_noop("%(autor)s mencionou você no card #%(numero)s “%(card)s”:"),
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
    Aviso(
        COLUNA,
        gettext_lazy("Cards que chegam às colunas de que sou responsável"),
        gettext_noop("%(autor)s pôs o card #%(numero)s “%(card)s” em %(coluna)s, a coluna de que você é responsável."),
    ),
)
MUDOU_O_STATUS = gettext_noop("%(autor)s mudou o status do card #%(numero)s “%(card)s” para %(status)s.")


def tipos(organizacao):
    """What the organization's people may be told about: the core's notices and those of its modules turned on."""
    return [*DO_NUCLEO, *(aviso for modulo in ligados(organizacao) for aviso in modulo.avisos)]


def desligados(membro):
    """The notices the member does not want by email."""
    preferencia = getattr(membro, "preferencia_de_notificacoes", None)
    return set(preferencia.desligados) if preferencia is not None else set()


def fora_do_app(membro):
    """The notices the member does not want in the app."""
    preferencia = getattr(membro, "preferencia_de_notificacoes", None)
    return set(preferencia.fora_do_app) if preferencia is not None else set()


def escolher(membro, por_email, no_app):
    """Saves what the member wants: the notices of `tipos` left out of `por_email` and of `no_app`, lists of codes, are
    turned off there. Notices of modules turned off now keep their choice, for when the module comes back."""
    oferecidos = {aviso.codigo for aviso in tipos(membro.organizacao)}
    preferencia, _criada = Preferencia.objects.get_or_create(membro=membro)

    def fora(antes, codigos):
        return sorted((set(antes) - oferecidos) | (oferecidos - set(codigos)))

    preferencia.desligados = fora(preferencia.desligados, por_email)
    preferencia.fora_do_app = fora(preferencia.fora_do_app, no_app)
    preferencia.save(update_fields=["desligados", "fora_do_app"])


# Queueing


def notificar(organizacao, destinatarios, tipo, autor, permissao="", **campos):
    """Creates the notice for each of these people who is a member and wants it, in the app or by email, leaving out
    whoever did it and those without `permissao`, when there is one."""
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
            organizacao=organizacao,
            destinatario_id=membro.usuario_id,
            tipo=tipo,
            autor=autor,
            dados=dados,
            por_email=tipo not in desligados(membro),
            no_app=tipo not in fora_do_app(membro),
            **campos,
        )
        for membro in membros
        if not permissao or membro.pode(permissao)
    ]
    fila = [notificacao for notificacao in fila if notificacao.por_email or notificacao.no_app]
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


def _mencionar(card, comentario, mencionados, autor):
    """Tells the people a comment calls, but those who cannot see the card: nothing would tell them what it is."""
    fora = {pessoa.pk for pessoa in mencionados_que_nao_veem(comentario)}
    pessoas = [pessoa for pessoa in mencionados if pessoa.pk not in fora]
    notificar(card.organizacao, pessoas, MENCAO, autor, card=card, comentario=comentario)


def card_comentado(sender, card, comentario, autor, mencionados=(), **kwargs):
    _mencionar(card, comentario, mencionados, autor)
    # whoever is called by name hears of that, not twice of the same comment
    ja_sabem = {pessoa.pk for pessoa in mencionados}
    participantes = [card.lider, card.criado_por, *card.equipe.all()]
    outros = [pessoa for pessoa in participantes if pessoa is not None and pessoa.pk not in ja_sabem]
    notificar(card.organizacao, outros, COMENTARIO, autor, card=card, comentario=comentario)


def comentario_editado(sender, card, comentario, mencionados, autor, **kwargs):
    # only whoever the edit has just called
    _mencionar(card, comentario, mencionados, autor)


def card_entrou_na_coluna(sender, card, vinculo, de_coluna, autor, **kwargs):
    # only moves: a card entering a flow is the flow's news, not its lead's
    if de_coluna is not None and card.lider_id:
        notificar(card.organizacao, [card.lider], MEUS_CARDS, autor, card=card, dados={"coluna": vinculo.coluna.nome})
    # whoever leads the card and looks after the column hears of the move once
    responsavel = vinculo.coluna.responsavel
    if responsavel is not None and (de_coluna is None or responsavel.pk != card.lider_id):
        notificar(card.organizacao, [responsavel], COLUNA, autor, card=card, dados={"coluna": vinculo.coluna.nome})


def status_alterado(sender, card, de, para, autor, **kwargs):
    if card.lider_id:
        notificar(card.organizacao, [card.lider], MEUS_CARDS, autor, card=card, dados={"status": para})


def aviso(
    sender, organizacao, destinatarios, tipo, autor=None, caminho="", permissao="", card=None, dados=None, **kwargs
):
    """A module's notice (trabalho.sinais.aviso)."""
    if tipo in {aviso.codigo for modulo in ligados(organizacao) for aviso in modulo.avisos}:
        notificar(organizacao, destinatarios, tipo, autor, permissao, caminho=caminho, card=card, dados=dados)


# Writing: the same lines for the app and for the email


def _autor(notificacao):
    if notificacao.autor is not None:
        return notificacao.autor.nome_de_exibicao
    if notificacao.dados.get("automacao"):
        return _("A automação “%(nome)s”") % {"nome": notificacao.dados["automacao"]}
    return _("Alguém")


def _linhas(fila, membro):
    """The lines of these notifications, as `(notification, {texto, trecho, caminho})`, without those about something
    the person can no longer see. Runs in the person's language and with the organization's words."""
    avisos = {aviso.codigo: aviso for aviso in tipos(membro.organizacao)}
    cards = {notificacao.card_id for notificacao in fila} - {None}
    tarefas = {notificacao.tarefa_id for notificacao in fila} - {None}
    cards = set(Card.objects.visiveis_para(membro).filter(pk__in=cards).values_list("pk", flat=True)) | {None}
    tarefas = set(Tarefa.objects.visiveis_para(membro).filter(pk__in=tarefas).values_list("pk", flat=True)) | {None}
    return [
        (notificacao, linha)
        for notificacao in fila
        if notificacao.card_id in cards
        and notificacao.tarefa_id in tarefas
        and (linha := _linha(notificacao, avisos)) is not None
    ]


def _linha(notificacao, avisos):
    """The notification's line; None when it no longer applies."""
    slug = notificacao.organizacao.slug
    card, tarefa = notificacao.card, notificacao.tarefa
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
    elif notificacao.comentario_id is not None:
        caminho = f"{reverse('trabalho:card', args=[slug, card.numero])}#evento-{notificacao.comentario_id}"
    elif card is not None:
        caminho = reverse("trabalho:card", args=[slug, card.numero])
    else:
        caminho = reverse("trabalho:tarefas", args=[slug])
    trecho = ""
    if notificacao.comentario is not None:
        trecho = Truncator(sem_marcas(notificacao.comentario.texto)).chars(300)
    return {"texto": texto, "trecho": trecho, "caminho": caminho}


# In the app


def _no_app(membro):
    return Notificacao.objects.filter(organizacao=membro.organizacao_id, destinatario=membro.usuario_id, no_app=True)


def nao_lidas(membro):
    """How many notifications the member has not seen."""
    return _no_app(membro).filter(lida_em=None).count()


def lista(membro):
    """The member's latest notifications, newest first, as `(notification, line)`. Those about something they can no
    longer see are left out, and stop counting as unread."""
    fila = list(
        _no_app(membro)
        .select_related("organizacao", "autor", "card", "tarefa", "comentario")
        .order_by("-criada_em", "-pk")[:NA_LISTA]
    )
    linhas = _linhas(fila, membro)
    mostradas = {notificacao.pk for notificacao, _linha in linhas}
    sumiram = [notificacao.pk for notificacao in fila if notificacao.lida_em is None and notificacao.pk not in mostradas]
    if sumiram:
        Notificacao.objects.filter(pk__in=sumiram).update(lida_em=timezone.now())
    return linhas


def abrir(membro, notificacao):
    """Marks the notification as seen and returns the address it leads to; None when there is nothing to see there
    anymore."""
    marcar_como_lidas(membro, pk=notificacao.pk)
    linhas = _linhas([notificacao], membro)
    return linhas[0][1]["caminho"] if linhas else None


def marcar_como_lidas(membro, **quais):
    return _no_app(membro).filter(lida_em=None, **quais).update(lida_em=timezone.now())


# Sending


def _encerrar(ids):
    """These have nothing more to do by email: the app keeps the ones it shows, and the others go."""
    Notificacao.objects.filter(pk__in=ids, no_app=False).delete()
    Notificacao.objects.filter(pk__in=ids).update(por_email=False)


def _enviar(organizacao_id, destinatario_id):
    """Sends the person one email with the organization's pending notifications. Returns whether one went out."""
    fila = list(
        Notificacao.objects.filter(organizacao_id=organizacao_id, destinatario_id=destinatario_id, por_email=True)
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
    # what they have seen in the app is no news, nor is a task already done
    novas = [
        notificacao
        for notificacao in fila
        if notificacao.tipo not in fora
        and notificacao.lida_em is None
        and not (notificacao.tarefa is not None and notificacao.tarefa.concluida)
    ]
    with translation.override(usuario.idioma or settings.LANGUAGE_CODE), vocabulario.ativar(organizacao):
        linhas = [
            linha | {"endereco": endereco(organizacao, linha["caminho"])} for _notificacao, linha in _linhas(novas, membro)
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
        _encerrar(ids)
        return False
    try:
        send_mail(assunto, corpo, None, [usuario.email])
    except Exception:
        logger.exception("[ERROR] could not send the notifications of organization %s", organizacao_id)
        Notificacao.objects.filter(pk__in=ids).update(tentativas=F("tentativas") + 1)
        _encerrar(Notificacao.objects.filter(pk__in=ids, tentativas__gte=TENTATIVAS).values_list("pk", flat=True))
        return False
    _encerrar(ids)
    return True


def enviar_pendentes():
    """Run by the worker: one email for each person and organization whose oldest notification has waited JANELA."""
    limite = timezone.now() - JANELA
    grupos = (
        Notificacao.objects.filter(por_email=True)
        .values("organizacao_id", "destinatario_id")
        .annotate(primeira=Min("criada_em"))
        .filter(primeira__lte=limite)
        .order_by()
    )
    return sum(_enviar(grupo["organizacao_id"], grupo["destinatario_id"]) for grupo in list(grupos))


def limpar_antigas():
    """Run by the worker: the app does not keep notifications forever."""
    return Notificacao.objects.filter(por_email=False, criada_em__lt=timezone.now() - GUARDAR).delete()[0]


def dados_pessoais(usuario, organizacoes):
    """What the person turned off in each organization, and how many notifications the app keeps and are waiting to go
    to them by email."""
    preferencias = Preferencia.objects.filter(membro__usuario=usuario).select_related("membro__organizacao")
    return {
        "desligados": [
            {
                "organizacao": preferencia.membro.organizacao.slug,
                "avisos": preferencia.desligados,
                "avisos_no_app": preferencia.fora_do_app,
            }
            for preferencia in preferencias
            if preferencia.desligados or preferencia.fora_do_app
        ],
        "no_app": Notificacao.objects.filter(destinatario=usuario, no_app=True).count(),
        "esperando_envio": Notificacao.objects.filter(destinatario=usuario, por_email=True).count(),
    }
