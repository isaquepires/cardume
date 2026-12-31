"""The automation engine: listens to the domain signals, schedules a run for each rule they trigger, and carries the
runs out, at once or, with a delay, from the worker (`manage.py trabalhador`).

Automations act as the system, through the same services as people (trabalho.servicos), so every change reaches the
card's timeline, credited to the automation, and fires the signals that may trigger other automations. Two limits
keep rules that trigger each other from running forever: a chain stops after PROFUNDIDADE_MAXIMA automations in a
row, and a rule runs at most LIMITE_POR_DIA times a day for the same card.

The modules have actions of their own (modulos.automacao): the engine runs the ones on in the flow after the core's.
"""

import logging
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from modulos.registro import acoes_de_automacao, ligado, obter
from trabalho import servicos, sinais
from trabalho import status as situacao
from trabalho.forms import equipes_da_organizacao
from trabalho.models import Card, Coluna, Tag, Tarefa, Vinculo

from .horario import executar_em
from .models import Automacao, Execucao

logger = logging.getLogger("cardume.automacoes")

PROFUNDIDADE_MAXIMA = 5
LIMITE_POR_DIA = 20
DIAS_DE_HISTORICO = 90

_profundidade = ContextVar("profundidade_das_automacoes", default=0)

# What a run notes, as codes with data, so each reader sees them in their own language (see textos)
NOTAS = {
    "sequencia": _("Parou aqui uma sequência de automações que disparam umas às outras."),
    "limite": _("Esta automação já rodou %(limite)s vezes hoje neste card."),
    "desligada": _("A automação foi desligada antes da hora."),
    "desligada_no_fluxo": _("As automações foram desligadas neste fluxo antes da hora."),
    "sem_varios_fluxos": _("Pulei um passo: pôr um card em outro fluxo está desligado na organização."),
    "sem_cards_filhos": _("Pulei um passo: criar cards filhos está desligado na organização."),
    "sem_cards_secretos": _("Pulei um passo: os cards secretos estão desligados na organização."),
    "sem_equipes": _("Pulei um passo: as equipes estão desligadas na organização."),
    "sem_aguardando": _("Pulei um passo: o status Aguardando está desligado na organização."),
    "fora_da_coluna": _("O card já não estava na coluna."),
    "sem_status": _("O card não estava com o status pedido."),
    "sem_a_tag": _("O card não tinha a tag pedida."),
    "com_a_tag": _("O card tinha a tag que impede a automação."),
    "com_lider": _("O card já tinha líder."),
    "sem_o_modulo": _("Pulei um passo: %(modulo)s está desligado."),
    "apagado": _("Pulei um passo: %(passo)s já não existe."),
    "moveu": _("Moveu para %(coluna)s."),
    "vinculou": _("Colocou o card em %(fluxo)s, na coluna %(coluna)s."),
    "status": _("Mudou o status para %(status)s."),
    "pos_tag": _("Pôs a tag %(tag)s."),
    "tirou_tag": _("Tirou a tag %(tag)s."),
    "lider": _("Pôs %(pessoa)s como líder."),
    "prazo": _("Mudou o prazo para %(data)s."),
    "sem_prazo": _("Tirou o prazo."),
    "na_equipe": _("Pôs na equipe: %(pessoas)s."),
    "fora_da_equipe": _("Tirou da equipe: %(pessoas)s."),
    "secreto": _("Deixou o card secreto."),
    "aberto": _("Deixou o card visível para quem vê o fluxo."),
    "tarefa": _("Criou a tarefa %(tarefa)s."),
    "filho": _("Criou o card filho #%(numero)s."),
    "saiu_do_fluxo": _("Tirou o card de %(fluxo)s."),
    "nada": _("Nada precisou mudar."),
    "erro": _("Não deu: %(texto)s"),
    "erro_inesperado": _("Erro inesperado. Os detalhes estão no log do servidor."),
}
PASSOS = {
    "mover_para": _("a coluna para onde mover"),
    "vincular_a": _("a coluna do outro fluxo"),
    "adicionar_tag": _("a tag para pôr"),
    "lider": _("a pessoa para liderar o card"),
    "equipe_por": _("alguém para pôr na equipe"),
    "equipes_por": _("uma equipe para pôr no card"),
}


def _nota(codigo, **dados):
    return {"nota": codigo, **dados}


def textos(execucao):
    """The run's notes, in the reader's language."""
    linhas = []
    for nota in execucao.notas:
        if "frase" in nota:  # a module's (modulos.automacao.nota)
            linhas.append(gettext(nota["frase"]) % nota.get("valores", {}))
            continue
        dados = {chave: valor for chave, valor in nota.items() if chave != "nota"}
        if "passo" in dados:
            dados["passo"] = PASSOS.get(dados["passo"], dados["passo"])
        if "status" in dados:
            dados["status"] = situacao.nome(dados["status"])
        if "modulo" in dados:
            dados["modulo"] = obter(dados["modulo"]).titulo if obter(dados["modulo"]) else dados["modulo"]
        if "data" in dados:
            dados["data"] = date_format(date.fromisoformat(dados["data"]), "SHORT_DATE_FORMAT")
        modelo = NOTAS.get(nota.get("nota"))
        linhas.append(str(modelo) % dados if modelo else "")
    return [linha for linha in linhas if linha]


@contextmanager
def _no_nivel(profundidade):
    token = _profundidade.set(profundidade)
    try:
        yield
    finally:
        _profundidade.reset(token)


# Triggers


def conectar():
    sinais.card_entrou_na_coluna.connect(_entrou_na_coluna, dispatch_uid="automacoes.entrou")
    sinais.card_saiu_do_fluxo.connect(_saiu_do_fluxo, dispatch_uid="automacoes.saiu_do_fluxo")
    sinais.tarefa_concluida.connect(_tarefa_concluida, dispatch_uid="automacoes.tarefa_concluida")


def _regras(coluna, gatilho):
    """The rules of the column for the trigger, unless automations are turned off in the column's flow."""
    return list(
        Automacao.objects.filter(coluna=coluna, gatilho=gatilho, ativa=True)
        .exclude(coluna__fluxo__modulos_desligados__contains=["automacoes"])
        .select_related("coluna__fluxo")
    )


def _entrou_na_coluna(sender, card, vinculo, de_coluna, **kwargs):
    if not ligado(card.organizacao, "automacoes"):
        return
    for regra in _regras(vinculo.coluna_id, Automacao.Gatilho.ENTROU):
        disparar(regra, card)
    if de_coluna is not None:
        for regra in _regras(de_coluna.pk, Automacao.Gatilho.SAIU):
            disparar(regra, card)


def _saiu_do_fluxo(sender, card, fluxo, de_coluna, **kwargs):
    if de_coluna is None or not ligado(card.organizacao, "automacoes"):
        return
    for regra in _regras(de_coluna.pk, Automacao.Gatilho.SAIU):
        disparar(regra, card)


def _tarefa_concluida(sender, tarefa, **kwargs):
    card = tarefa.card
    if card is None or not ligado(card.organizacao, "automacoes"):
        return
    colunas = list(Vinculo.objects.filter(card=card).values_list("coluna_id", flat=True))
    # a private task is between the people in it: a rule set on one would tell others that it is done
    if not tarefa.privada:
        for coluna_id in colunas:
            for regra in _regras(coluna_id, Automacao.Gatilho.TAREFA_CONCLUIDA):
                if _e_a_tarefa(regra, tarefa):
                    disparar(regra, card)
    if Tarefa.objects.filter(card=card, concluida_em__isnull=True).exists():
        return
    for coluna_id in colunas:
        for regra in _regras(coluna_id, Automacao.Gatilho.TAREFAS_CONCLUIDAS):
            disparar(regra, card)


def _e_a_tarefa(regra, tarefa):
    """Whether the task is the one the rule waits for, by its title; a rule that names none waits for any."""
    titulo = regra.condicoes.get("tarefa")
    return not titulo or titulo.strip().casefold() == tarefa.titulo.strip().casefold()


def disparar(regra, card):
    """Schedules a run of the rule for the card and, without a delay, carries it out now, unless something in it takes
    long and is the worker's to do. Never raises: a failing automation must not undo what the person did."""
    agora = timezone.now()
    if _profundidade.get() >= PROFUNDIDADE_MAXIMA:
        return _registrar_pulada(regra, card, _nota("sequencia"))
    ontem = agora - timedelta(days=1)
    if Execucao.objects.filter(automacao=regra, card=card, criada_em__gte=ontem).count() >= LIMITE_POR_DIA:
        return _registrar_pulada(regra, card, _nota("limite", limite=LIMITE_POR_DIA))
    quando = executar_em(regra, agora)
    # a rule that waits starts a new chain when its time comes: a reminder that repeats is not a loop
    execucao = Execucao.objects.create(
        automacao=regra, card=card, executar_em=quando, profundidade=1 if quando > agora else _profundidade.get() + 1
    )
    if quando <= agora and not _e_do_trabalhador(regra):
        with _no_nivel(execucao.profundidade), transaction.atomic():
            executar(execucao)
    return execucao


def _e_do_trabalhador(regra):
    guardadas = regra.acoes.get("modulos")
    if not guardadas:
        return False
    return any(guardadas.get(codigo) and acao.no_trabalhador for codigo, acao in acoes_de_automacao(regra.coluna.fluxo).items())


def _registrar_pulada(regra, card, nota):
    return Execucao.objects.create(
        automacao=regra, card=card, estado=Execucao.Estado.PULADA, feita_em=timezone.now(), notas=[nota]
    )


# Runs


def rodar_agendadas(limite=200):
    """For the worker: carries out the runs whose time has come, each in its own transaction, then clears the old
    history. Several workers may run side by side: each run is taken by one of them only."""
    for _vez in range(limite):
        with transaction.atomic():
            execucao = (
                Execucao.objects.select_for_update(skip_locked=True)
                .filter(estado=Execucao.Estado.AGENDADA, executar_em__lte=timezone.now())
                .order_by("executar_em", "pk")
                .first()
            )
            if execucao is None:
                break
            with _no_nivel(execucao.profundidade):
                executar(execucao)
    Execucao.objects.filter(criada_em__lt=timezone.now() - timedelta(days=DIAS_DE_HISTORICO)).delete()


def _terminar(execucao, estado, notas):
    execucao.estado, execucao.notas, execucao.feita_em = estado, notas, timezone.now()
    execucao.save(update_fields=["estado", "notas", "feita_em"])


def executar(execucao):
    """Carries out one run: checks that the rule is still on and the card still where it was, then the conditions,
    then runs the actions in a savepoint, so a failure records the error and changes nothing."""
    regra = Automacao.objects.select_related("coluna__fluxo", "organizacao__plano").get(pk=execucao.automacao_id)
    card = Card.objects.select_related("organizacao").get(pk=execucao.card_id)
    if not regra.ativa or not ligado(regra.organizacao, "automacoes"):
        return _terminar(execucao, Execucao.Estado.PULADA, [_nota("desligada")])
    if "automacoes" in (regra.coluna.fluxo.modulos_desligados or []):
        return _terminar(execucao, Execucao.Estado.PULADA, [_nota("desligada_no_fluxo")])
    if regra.gatilho != Automacao.Gatilho.SAIU and not Vinculo.objects.filter(card=card, coluna=regra.coluna).exists():
        return _terminar(execucao, Execucao.Estado.PULADA, [_nota("fora_da_coluna")])
    falha = _condicao_que_falha(regra, card)
    if falha:
        return _terminar(execucao, Execucao.Estado.PULADA, [falha])
    try:
        with transaction.atomic(), servicos.por_automacao(regra.nome):
            feito = _acoes(regra, card)
    except ValidationError as erro:
        return _terminar(execucao, Execucao.Estado.ERRO, [_nota("erro", texto=" ".join(erro.messages))])
    except Exception:
        logger.exception("[ERROR] automation %s failed on card %s", regra.pk, card.pk)
        return _terminar(execucao, Execucao.Estado.ERRO, [_nota("erro_inesperado")])
    return _terminar(execucao, Execucao.Estado.FEITA, feito or [_nota("nada")])


def _condicao_que_falha(regra, card):
    condicoes = regra.condicoes
    if condicoes.get("status") and not situacao.combina(card, condicoes["status"]):
        return _nota("sem_status")
    tags = set(card.tags.values_list("pk", flat=True))
    if condicoes.get("com_tag") and condicoes["com_tag"] not in tags:
        return _nota("sem_a_tag")
    if condicoes.get("sem_tag") and condicoes["sem_tag"] in tags:
        return _nota("com_a_tag")
    if condicoes.get("sem_lider") and card.lider_id is not None:
        return _nota("com_lider")
    return None


def _membro(organizacao, usuario_id):
    return get_user_model().objects.filter(pk=usuario_id, participacoes__organizacao=organizacao).first()


def _acoes_dos_modulos(regra, card):
    """The modules' own actions, the slow ones last: an email is only sent when nothing else can fail."""
    guardadas = {codigo: acao for codigo, acao in (regra.acoes.get("modulos") or {}).items() if acao}
    if not guardadas:
        return []
    fluxo = regra.coluna.fluxo
    ligadas = acoes_de_automacao(fluxo)
    desligados = dict.fromkeys(codigo.partition(".")[0] for codigo in guardadas if codigo not in ligadas)
    notas = [_nota("sem_o_modulo", modulo=codigo) for codigo in desligados]
    for codigo in sorted(guardadas.keys() & ligadas.keys(), key=lambda codigo: (ligadas[codigo].no_trabalhador, codigo)):
        notas.extend(ligadas[codigo].fazer(guardadas[codigo], card, fluxo))
    return notas


def _nomes(pessoas):
    return ", ".join(pessoa.nome_de_exibicao for pessoa in pessoas)


def _novo_prazo(prazo, card):
    """The due date the action gives the card: so many days from today, or from the one it has, or none."""
    if prazo["de"] == "tirar":
        return None
    comeco = card.prazo if prazo["de"] == "atual" and card.prazo else timezone.localdate()
    return comeco + timedelta(days=prazo.get("dias") or 0)


def _acoes(regra, card):
    """Runs the rule's actions in a fixed order and returns notes on what was done."""
    acoes, organizacao, feito = regra.acoes, regra.organizacao, []

    if acoes.get("mover_para"):
        coluna = Coluna.objects.filter(pk=acoes["mover_para"], fluxo=regra.coluna.fluxo).first()
        vinculo = Vinculo.objects.filter(card=card, fluxo=regra.coluna.fluxo).first()
        if coluna is None:
            feito.append(_nota("apagado", passo="mover_para"))
        elif vinculo is not None and vinculo.coluna_id != coluna.pk:
            servicos.mover_card(vinculo, coluna, None)
            feito.append(_nota("moveu", coluna=coluna.nome))

    if acoes.get("vincular_a") and not organizacao.recursos["varios_fluxos"]:
        feito.append(_nota("sem_varios_fluxos"))
    elif acoes.get("vincular_a"):
        coluna = Coluna.objects.filter(pk=acoes["vincular_a"], fluxo__organizacao=organizacao).select_related("fluxo").first()
        if coluna is None:
            feito.append(_nota("apagado", passo="vincular_a"))
        elif not Vinculo.objects.filter(card=card, fluxo=coluna.fluxo).exists():
            servicos.vincular_card(card, coluna, None)
            feito.append(_nota("vinculou", fluxo=coluna.fluxo.nome, coluna=coluna.nome))

    if acoes.get("status") == Card.Status.AGUARDANDO and not organizacao.recursos["aguardando"]:
        feito.append(_nota("sem_aguardando"))
    elif acoes.get("status") and servicos.alterar_status(card, acoes["status"], None):
        feito.append(_nota("status", status=acoes["status"]))

    # what changes in the card itself goes in one edit, and so in one line of its timeline
    valores = {}
    tags_antes = list(card.tags.all())
    tags = set(tags_antes)
    if acoes.get("adicionar_tag"):
        tag = Tag.objects.filter(pk=acoes["adicionar_tag"], organizacao=organizacao).first()
        if tag is None:
            feito.append(_nota("apagado", passo="adicionar_tag"))
        elif tag not in tags:
            tags.add(tag)
            feito.append(_nota("pos_tag", tag=tag.nome))
    if acoes.get("remover_tag"):
        tag = next((tag for tag in tags if tag.pk == acoes["remover_tag"]), None)
        if tag is not None:
            tags.discard(tag)
            feito.append(_nota("tirou_tag", tag=tag.nome))
    if tags != set(tags_antes):
        valores["tags"] = list(tags)

    if (acoes.get("prazo") or {}).get("de"):
        prazo = _novo_prazo(acoes["prazo"], card)
        if prazo != card.prazo:
            valores["prazo"] = prazo
            feito.append(_nota("prazo", data=prazo.isoformat()) if prazo else _nota("sem_prazo"))

    if acoes.get("lider"):
        lider = _membro(organizacao, acoes["lider"])
        if lider is None:
            feito.append(_nota("apagado", passo="lider"))
        elif card.lider_id != lider.pk:
            valores["lider"] = lider
            feito.append(_nota("lider", pessoa=lider.nome_de_exibicao))

    if acoes.get("equipe_por") or acoes.get("equipes_por") or acoes.get("equipe_tirar"):
        equipe = {pessoa.pk: pessoa for pessoa in card.equipe.all()}
        entram = [_membro(organizacao, pessoa) for pessoa in acoes.get("equipe_por") or []]
        if None in entram:
            feito.append(_nota("apagado", passo="equipe_por"))
        if acoes.get("equipes_por"):
            inteiras = list(equipes_da_organizacao(organizacao).filter(pk__in=acoes["equipes_por"]).prefetch_related("pessoas"))
            if len(inteiras) < len(acoes["equipes_por"]):
                feito.append(_nota("apagado", passo="equipes_por") if organizacao.recursos["equipes"] else _nota("sem_equipes"))
            # besides the ones chosen one by one, and but for the ones the rule takes off
            ja = {pessoa.pk for pessoa in entram if pessoa is not None} | set(acoes.get("equipe_tirar") or [])
            entram += {pessoa.pk: pessoa for inteira in inteiras for pessoa in inteira.pessoas.all() if pessoa.pk not in ja}.values()
        entram = [pessoa for pessoa in entram if pessoa is not None and pessoa.pk not in equipe]
        saem = [equipe[pessoa] for pessoa in acoes.get("equipe_tirar") or [] if pessoa in equipe]
        if entram:
            feito.append(_nota("na_equipe", pessoas=_nomes(entram)))
        if saem:
            feito.append(_nota("fora_da_equipe", pessoas=_nomes(saem)))
        if entram or saem:
            valores["equipe"] = [pessoa for pessoa in (*equipe.values(), *entram) if pessoa not in saem]

    if acoes.get("sigilo") and not organizacao.recursos["cards_secretos"]:
        feito.append(_nota("sem_cards_secretos"))
    elif acoes.get("sigilo") and card.secreto != (acoes["sigilo"] == "secreto"):
        valores["secreto"] = not card.secreto
        feito.append(_nota(acoes["sigilo"]))

    if valores:
        servicos.editar_card(card, None, **valores)

    tarefa = acoes.get("tarefa") or {}
    if tarefa.get("titulo"):
        responsavel = None
        if tarefa.get("responsavel") == "lider":
            responsavel = card.lider
        elif tarefa.get("responsavel"):
            responsavel = _membro(organizacao, tarefa["responsavel"])
        prazo = None
        if tarefa.get("prazo_em_dias") is not None:
            prazo = timezone.localdate() + timedelta(days=tarefa["prazo_em_dias"])
        servicos.criar_tarefa(organizacao, tarefa["titulo"], None, card=card, responsavel=responsavel, prazo=prazo)
        feito.append(_nota("tarefa", tarefa=tarefa["titulo"]))

    filho = acoes.get("card_filho") or {}
    if filho.get("titulo") and not organizacao.recursos["cards_filhos"]:
        feito.append(_nota("sem_cards_filhos"))
    elif filho.get("titulo"):
        novo = servicos.criar_card(organizacao, filho["titulo"], None, card_pai=card)
        if card.lider_id:
            servicos.editar_card(novo, None, lider=card.lider)
        feito.append(_nota("filho", numero=novo.numero))

    feito.extend(_acoes_dos_modulos(regra, card))

    # last, so everything above still finds the card in the flow
    if acoes.get("tirar_do_fluxo"):
        vinculo = Vinculo.objects.filter(card=card, fluxo=regra.coluna.fluxo).select_related("fluxo", "coluna").first()
        if vinculo is not None:
            servicos.desvincular_card(vinculo, None)
            feito.append(_nota("saiu_do_fluxo", fluxo=vinculo.fluxo.nome))

    return feito
