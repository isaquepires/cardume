"""The rules of the work. Every state change to flows, cards and tasks goes through here.

Each function runs in a transaction, writes the Evento to the card's timeline and, after the commit, fires the
matching domain signal (see sinais.py). The pages, the future API and the automations all call these same functions.
"""

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from dataclasses import dataclass, field
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Max, Q, prefetch_related_objects
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, gettext_noop

from modulos import registro
from organizacoes import auditoria
from organizacoes.models import Membro

from . import mencoes, sinais
from .models import Card, Coluna, Cor, Evento, Fluxo, GrupoDeTarefas, Tag, Tarefa, Vinculo

ESPACO = 1024  # how far cards step forward when one moves in before them, leaving room for the next ones

# the colors new flows take turns with; gray stays for whoever picks it
CORES_DE_FLUXO = [Cor.AZUL, Cor.VERDE, Cor.LARANJA, Cor.ROXO, Cor.ROSA, Cor.AMARELO, Cor.VERMELHO]

CRIOU_O_GRUPO = gettext_noop("criou o grupo de tarefas %(grupo)s: %(tarefas)s.")

COLUNAS_PADRAO = [gettext_lazy("Entrada"), gettext_lazy("A fazer"), gettext_lazy("Fazendo"), gettext_lazy("Concluído")]


def colunas_padrao():
    """The columns a new flow gets, in the current language."""
    return [str(nome) for nome in COLUNAS_PADRAO]


# the automation running right now, if any: the events it causes name it in the timeline
_automacao = ContextVar("automacao_em_curso", default="")


@contextmanager
def por_automacao(nome):
    """Inside this block, the events written without an author say this automation made them."""
    token = _automacao.set(nome)
    try:
        yield
    finally:
        _automacao.reset(token)


def automacao_atual():
    """The name of the automation doing the current change, or None when a person is doing it."""
    return _automacao.get()


def _avisar_depois_do_commit(sinal, **dados):
    # the receivers run in the context of the change (which automation made it, how deep a chain of automations
    # is), not in whatever context happens to be current when the transaction commits
    contexto = copy_context()
    transaction.on_commit(lambda: contexto.run(sinal.send, sender=Card, **dados))


def _registrar(card, tipo, autor, **campos):
    if autor is None and _automacao.get():
        campos["dados"] = {**campos.get("dados", {}), "automacao": _automacao.get()}
    return Evento.objects.create(card=card, tipo=tipo, autor=autor, **campos)


def _exigir_mesma_organizacao(organizacao_id, *objetos):
    for objeto in objetos:
        if objeto is not None and objeto.organizacao_id != organizacao_id:
            raise ValidationError(_("Os itens precisam ser da mesma organização."))


def _exigir_membros(organizacao_id, usuarios):
    ids = {u.pk for u in usuarios if u is not None}
    if not ids:
        return
    membros = set(
        Membro.objects.filter(organizacao_id=organizacao_id, usuario_id__in=ids).values_list("usuario_id", flat=True)
    )
    if membros != ids:
        raise ValidationError(_("Só membros da organização podem participar."))


# Flows


def proxima_cor(organizacao):
    """A color for a new flow: the one the organization's flows use least, so the menu tells them apart."""
    usadas = Counter(Fluxo.objects.filter(organizacao=organizacao).values_list("cor", flat=True))
    return min(CORES_DE_FLUXO, key=lambda cor: usadas[cor])


@transaction.atomic
def criar_fluxo(organizacao, nome, autor, *, colunas=None, descricao="", privado=False, categoria="", cor=""):
    """Creates the flow with the columns in the given order. `colunas` are names, or dicts with `nome` and optionally
    `tipo`, `limite_wip`, `tempo_estimado_horas`, `sem_entrada_a_mao` and `instrucoes` (as flow templates give them); a column
    without a type is the intake one when it comes first, the done one when it comes last and an in-progress one otherwise. Without a
    `cor`, the flow gets the next one (see `proxima_cor`)."""
    colunas = [coluna if isinstance(coluna, dict) else {"nome": coluna} for coluna in (colunas or colunas_padrao())]
    colunas = [{**coluna, "nome": str(coluna["nome"]).strip()} for coluna in colunas if str(coluna["nome"]).strip()]
    if not colunas:
        raise ValidationError(_("O fluxo precisa de pelo menos uma coluna."))
    if any(coluna.get("tipo") not in (None, *Coluna.Tipo.values) for coluna in colunas):
        raise ValidationError(_("Tipo de coluna inválido."))
    fluxo = Fluxo.objects.create(
        organizacao=organizacao,
        nome=nome.strip(),
        descricao=descricao,
        categoria=categoria,
        cor=cor or proxima_cor(organizacao),
        privado=privado,
        criado_por=autor,
    )
    for ordem, coluna in enumerate(colunas):
        tipo = coluna.get("tipo")
        if tipo is None:
            if ordem == 0:
                tipo = Coluna.Tipo.ENTRADA
            elif ordem == len(colunas) - 1:
                tipo = Coluna.Tipo.FINALIZADO
            else:
                tipo = Coluna.Tipo.ANDAMENTO
        Coluna.objects.create(
            fluxo=fluxo,
            nome=coluna["nome"][:80],
            ordem=ordem,
            tipo=tipo,
            limite_wip=coluna.get("limite_wip"),
            tempo_estimado_horas=coluna.get("tempo_estimado_horas"),
            sem_entrada_a_mao=coluna.get("sem_entrada_a_mao") is True,
            instrucoes=str(coluna.get("instrucoes") or "")[:3000],
        )
    if privado and autor is not None:
        fluxo.membros.add(autor)
    auditoria.registrar(organizacao, auditoria.Acao.FLUXO_CRIADO, autor, fluxo=fluxo.nome)
    return fluxo


# Cards


@transaction.atomic
def criar_card(organizacao, titulo, autor, *, coluna=None, descricao="", card_pai=None, copia_de=None, de_tarefa=False, a_mao=True):
    """Creates the card with the organization's next number and, when a column is given, puts it in that column's flow.
    `copia_de` is the card it is a copy of, which the timeline names (see `duplicar_card`); `de_tarefa` says it was a
    task until now (see `transformar_em_card`); `a_mao` is as in `vincular_card`."""
    titulo = titulo.strip()
    if not titulo:
        raise ValidationError(_("O card precisa de um título."))
    _exigir_mesma_organizacao(organizacao.pk, card_pai, coluna.fluxo if coluna else None)
    card = Card.objects.create(
        organizacao=organizacao,
        numero=organizacao.proximo_numero_de_card(),
        titulo=titulo[:200],
        descricao=descricao,
        card_pai=card_pai,
        criado_por=autor,
    )
    origem = {"copia_de": copia_de.numero} if copia_de else {"de_tarefa": True} if de_tarefa else {}
    _registrar(card, Evento.Tipo.CRIADO, autor, dados=origem)
    if card_pai is not None:
        _registrar(card_pai, Evento.Tipo.CARD_FILHO, autor, dados={"numero": card.numero, "titulo": card.titulo})
    _avisar_depois_do_commit(sinais.card_criado, card=card, autor=autor)
    if coluna is not None:
        vincular_card(card, coluna, autor, a_mao=a_mao)
    return card


@transaction.atomic
def duplicar_card(card, membro, titulo, *, colunas=(), pessoas=True, tarefas=True, prazos=False):
    """Creates a copy of the card in the name of the member, in the given columns (of flows they see).

    The description, the tags, the privacy, the parent card and what the modules copy (custom fields, contacts...)
    always come. `pessoas` brings the lead and the team, `tarefas` the tasks the member sees, all open, with their
    groups, and `prazos` the due dates of both. Comments, files and what happened to the original stay with it."""
    autor, organizacao = membro.usuario, card.organizacao
    da_equipe = set(Membro.objects.filter(organizacao=organizacao).values_list("usuario_id", flat=True))
    # a secret card's title must not show in its parent's timeline
    copia = criar_card(
        organizacao,
        titulo,
        autor,
        descricao=card.descricao,
        card_pai=None if card.secreto else card.card_pai,
        copia_de=card,
    )
    copia.card_pai = card.card_pai
    valores = {"tags": list(card.tags.all()), "secreto": card.secreto}
    if pessoas:
        valores["lider"] = card.lider if card.lider_id in da_equipe else None
        valores["equipe"] = [pessoa for pessoa in card.equipe.all() if pessoa.pk in da_equipe]
    if prazos:
        valores["prazo"] = card.prazo
    editar_card(copia, autor, **valores)
    for coluna in colunas:
        vincular_card(copia, coluna, autor)
    if tarefas:
        grupos = {grupo.pk: criar_grupo_de_tarefas(copia, grupo.nome) for grupo in card.grupos_de_tarefas.all()}
        for tarefa in Tarefa.objects.visiveis_para(membro).filter(card=card).select_related("responsavel").order_by("pk"):
            nova = Tarefa.objects.create(
                organizacao=organizacao,
                card=copia,
                grupo=grupos.get(tarefa.grupo_id),
                titulo=tarefa.titulo,
                descricao=tarefa.descricao,
                responsavel=tarefa.responsavel if pessoas and tarefa.responsavel_id in da_equipe else None,
                prazo=tarefa.prazo if prazos else None,
                hora=tarefa.hora if prazos else None,
                prioridade=tarefa.prioridade,
                privada=tarefa.privada,
                marco=tarefa.marco,
                criada_por=autor,
            )
            nova.tags.set(tarefa.tags.all())
            # no timeline line for each: the card's first one already says it is a copy
            _avisar_depois_do_commit(sinais.tarefa_criada, tarefa=nova, autor=autor)
    registro.copiar_card(card, copia, membro, prazos=prazos)
    return copia


def pode_apagar_card(membro, card):
    """Who may delete a card they see: whoever has the permission for it and, since it is so easy to create one by
    mistake, its creator, for as long as nobody else has done anything in it."""
    if membro.pode("cards.apagar"):
        return True
    eu = membro.usuario_id
    if card.criado_por_id != eu or not membro.pode("cards.editar"):
        return False
    por_automacao = Q(autor__isnull=True, dados__has_key="automacao")
    de_outros = card.eventos.filter(~Q(autor_id=eu) | Q(autor__isnull=True)).exclude(por_automacao)
    tarefas_de_outros = card.tarefas.filter(criada_por__isnull=False).exclude(criada_por_id=eu)
    return not de_outros.exists() and not tarefas_de_outros.exists()


@transaction.atomic
def apagar_card(card, autor):
    """Deletes the card for good, with its tasks, its timeline and what the modules keep about it. Its child cards
    stay, on their own, and the organization's audit log says who did it."""
    sinais.card_sera_apagado.send(sender=Card, card=card, autor=autor)
    auditoria.registrar(card.organizacao, auditoria.Acao.CARD_APAGADO, autor, numero=card.numero, titulo=card.titulo)
    card.delete()


@dataclass
class TarefaNova:
    titulo: str
    grupo: str = ""  # the name of its group on the card, if any
    concluida: bool = False


@dataclass
class CardNovo:
    """A card for `criar_cards_em_lote`."""

    titulo: str
    descricao: str = ""
    coluna: Coluna | None = None
    status: str = Card.Status.ATIVO
    prazo: date | None = None
    lider: object = None
    equipe: list = field(default_factory=list)
    tags: list = field(default_factory=list)
    tarefas: list = field(default_factory=list)  # of TarefaNova
    comentarios: list = field(default_factory=list)  # texts, oldest first


@transaction.atomic
def criar_cards_em_lote(organizacao, novos, autor, frase, **valores):
    """Creates many cards brought from somewhere else (a file, another tool), all or none, in a fixed number of
    queries. `frase` and `valores` are the timeline line that tells where each came from, as in `registrar_no_card`.

    It sends no domain signals but `cards_em_lote`: work that already existed must not fire automations, webhooks or
    emails, by the hundreds. The move line is marked `importado`, so a card that comes already in a done column does not count in the
    reports as finished today. Returns the cards, in the given order."""
    novos = list(novos)
    if not novos:
        return []
    if any(not novo.titulo.strip() for novo in novos):
        raise ValidationError(_("O card precisa de um título."))
    if any(novo.status not in Card.Status.values for novo in novos):
        raise ValidationError(_("Status inválido."))
    _exigir_membros(organizacao.pk, {pessoa for novo in novos for pessoa in (novo.lider, *novo.equipe)})
    _exigir_mesma_organizacao(
        organizacao.pk, *{novo.coluna.fluxo for novo in novos if novo.coluna}, *{tag for novo in novos for tag in novo.tags}
    )
    agora = timezone.now()
    cards = Card.objects.bulk_create(
        Card(
            organizacao=organizacao,
            numero=numero,
            titulo=novo.titulo.strip()[:200],
            descricao=novo.descricao,
            status=novo.status,
            finalizado_em=None if novo.status in Card.ABERTOS else agora,
            prazo=novo.prazo,
            lider=novo.lider,
            criado_por=autor,
        )
        for numero, novo in zip(organizacao.reservar_numeros_de_card(len(novos)), novos, strict=True)
    )
    pares = list(zip(cards, novos, strict=True))
    Card.equipe.through.objects.bulk_create(
        Card.equipe.through(card=card, usuario=pessoa) for card, novo in pares for pessoa in dict.fromkeys(novo.equipe)
    )
    Card.tags.through.objects.bulk_create(
        Card.tags.through(card=card, tag=tag) for card, novo in pares for tag in dict.fromkeys(novo.tags)
    )

    ultimas = dict(
        Vinculo.objects.filter(coluna__in={novo.coluna for novo in novos if novo.coluna})
        .order_by()
        .values_list("coluna")
        .annotate(Max("posicao"))
    )
    vinculos, eventos = [], []
    for card, novo in pares:
        eventos.append(
            Evento(card=card, tipo=Evento.Tipo.MODULO, autor=autor, quando=agora, dados={"frase": frase, "valores": valores})
        )
        if novo.coluna is not None:
            posicao = ultimas[novo.coluna.pk] = ultimas.get(novo.coluna.pk, -1) + 1
            vinculos.append(
                Vinculo(
                    card=card,
                    fluxo=novo.coluna.fluxo,
                    coluna=novo.coluna,
                    posicao=posicao,
                    entrou_no_fluxo_em=agora,
                    entrou_na_coluna_em=agora,
                )
            )
            eventos.append(
                Evento(
                    card=card,
                    tipo=Evento.Tipo.VINCULADO,
                    autor=autor,
                    quando=agora,
                    fluxo=novo.coluna.fluxo,
                    para_coluna=novo.coluna,
                    dados={"importado": True},
                )
            )
        eventos.extend(
            Evento(card=card, tipo=Evento.Tipo.COMENTARIO, autor=autor, quando=agora, texto=texto.strip())
            for texto in novo.comentarios
            if texto.strip()
        )
    Vinculo.objects.bulk_create(vinculos)
    Evento.objects.bulk_create(eventos)

    grupos = {}
    for card, novo in pares:
        for tarefa in novo.tarefas:
            nome = tarefa.grupo.strip()[:80]
            if nome and (card.pk, nome) not in grupos:
                grupos[card.pk, nome] = GrupoDeTarefas(card=card, nome=nome)
    GrupoDeTarefas.objects.bulk_create(grupos.values())
    Tarefa.objects.bulk_create(
        Tarefa(
            organizacao=organizacao,
            card=card,
            grupo=grupos.get((card.pk, tarefa.grupo.strip()[:80])),
            titulo=tarefa.titulo.strip()[:200],
            concluida_em=agora if tarefa.concluida else None,
            criada_por=autor,
        )
        for card, novo in pares
        for tarefa in novo.tarefas
        if tarefa.titulo.strip()
    )
    _avisar_depois_do_commit(sinais.cards_em_lote, fluxos={vinculo.fluxo_id for vinculo in vinculos})
    return cards


def tabelas_com_cards(cards):
    """The tables, the modules' included, with rows about any of these cards: {"app.Model.field": card ids}."""
    return tabelas_com(Card, cards)


def tabelas_com(modelo, objetos):
    """The tables, the modules' included, with rows about any of these objects, given by themselves or by their ids:
    {"app.Model.field": ids}."""
    encontradas = {}
    for relacao in modelo._meta.get_fields(include_hidden=True):
        # a many-to-many shows through the foreign key of its own table
        if not relacao.auto_created or relacao.concrete or relacao.many_to_many:
            continue
        campo = relacao.field
        ids = set(campo.model._base_manager.filter(**{f"{campo.name}__in": objetos}).values_list(campo.attname, flat=True))
        if ids:
            encontradas[f"{campo.model._meta.label}.{campo.name}"] = ids
    return encontradas


def cards_sem_uso(cards, desde, tabelas):
    """Of the cards created together (`criar_cards_em_lote`), the ones nobody touched after the moment `desde`: no new
    line in the timeline nor new task (a private one leaves no line), and nothing about them in tables other than
    `tabelas`, the ones that already had rows about them at that moment (see `tabelas_com_cards`)."""
    ids = set(cards.values_list("pk", flat=True))
    usados = set(Evento.objects.filter(card__in=ids, quando__gt=desde).values_list("card_id", flat=True))
    usados |= set(
        Tarefa.objects.filter(Q(criada_em__gt=desde) | Q(concluida_em__gt=desde), card__in=ids).values_list("card_id", flat=True)
    )
    for tabela, com_linhas in tabelas_com_cards(ids).items():
        if tabela not in tabelas:
            usados |= com_linhas
    return ids - usados


@transaction.atomic
def desfazer_lote(cards, desde, tabelas):
    """Deletes the cards created together that nobody touched since. Returns how many went and the ones that stay."""
    travados = Card.objects.filter(pk__in=list(cards.select_for_update().values_list("pk", flat=True)))
    sem_uso = cards_sem_uso(travados, desde, tabelas)
    ficam = list(travados.exclude(pk__in=sem_uso).order_by("numero"))
    travados.filter(pk__in=sem_uso).delete()
    return len(sem_uso), ficam


CAMPOS_SIMPLES = {"titulo", "descricao", "prazo", "secreto", "lider"}
CAMPOS_MULTIPLOS = {"equipe", "tags"}


@transaction.atomic
def editar_card(card, autor, **valores):
    """Changes the given fields and records which ones changed. Returns the list of changed fields."""
    desconhecidos = set(valores) - CAMPOS_SIMPLES - CAMPOS_MULTIPLOS
    if desconhecidos:
        raise TypeError(f"Campos que não se editam por aqui: {', '.join(sorted(desconhecidos))}")
    if "titulo" in valores:
        valores["titulo"] = valores["titulo"].strip()
        if not valores["titulo"]:
            raise ValidationError(_("O card precisa de um título."))
    _exigir_membros(card.organizacao_id, [valores.get("lider"), *valores.get("equipe", [])])
    _exigir_mesma_organizacao(card.organizacao_id, *valores.get("tags", []))

    alterados = []
    antes = {}
    for campo, valor in valores.items():
        if campo in CAMPOS_SIMPLES:
            if getattr(card, campo) != valor:
                antes[campo] = getattr(card, campo)
                setattr(card, campo, valor)
                alterados.append(campo)
        else:
            atuais = set(getattr(card, campo).values_list("pk", flat=True))
            if atuais != {objeto.pk for objeto in valor}:
                antes[campo] = atuais
                getattr(card, campo).set(valor)
                alterados.append(campo)
    if alterados:
        card.save()
        # field names, not labels, so the timeline shows them in the reader's language (Evento.campos_editados)
        _registrar(card, Evento.Tipo.EDITADO, autor, dados={"campos": alterados})
        _avisar_depois_do_commit(sinais.card_editado, card=card, campos=alterados, antes=antes, autor=autor)
    return alterados


def registrar_no_card(card, autor, frase, *, a_cada=None, **valores):
    """For modules: writes a line of their own in the card's timeline. `frase` follows the author's name ("sent an
    email to the contacts: %(assunto)s."), untranslated (gettext_noop), and the timeline shows it in each reader's
    language; `valores` fill it and must be ready for JSON. With `a_cada` (a timedelta), the author's same sentence
    is written at most once in that time, for conversations kept on a page of their own."""
    if a_cada is not None:
        ha_pouco = Evento.objects.filter(
            card=card, tipo=Evento.Tipo.MODULO, autor=autor, dados__frase=frase, quando__gt=timezone.now() - a_cada
        ).first()
        if ha_pouco is not None:
            return ha_pouco
    return _registrar(card, Evento.Tipo.MODULO, autor, dados={"frase": frase, "valores": valores})


def registrar_edicao(card, autor, campos):
    """For modules that keep their own data about a card (custom fields...): writes the timeline line saying which of
    those fields the author changed. `campos` are the names as people see them; a module's own word goes in
    untranslated (gettext_noop), and the timeline shows it in each reader's language."""
    if campos:
        _registrar(card, Evento.Tipo.EDITADO, autor, dados={"campos": list(campos)})


@transaction.atomic
def alterar_status(card, status, autor):
    if status not in Card.Status.values:
        raise ValidationError(_("Status inválido."))
    if status == Card.Status.AGUARDANDO != card.status and not card.organizacao.recursos["aguardando"]:
        raise ValidationError(_("O status Aguardando está desligado na organização."))
    antigo = card.status
    if antigo == status:
        return False
    card.status = status
    card.finalizado_em = None if card.aberto else timezone.now()
    card.save(update_fields=["status", "finalizado_em", "atualizado_em"])
    _registrar(card, Evento.Tipo.STATUS, autor, dados={"de": antigo, "para": status})
    _avisar_depois_do_commit(sinais.status_alterado, card=card, de=antigo, para=status, autor=autor)
    return True


@transaction.atomic
def comentar(card, autor, texto):
    texto = texto.strip()
    if not texto:
        raise ValidationError(_("O comentário está vazio."))
    achados = mencoes.achar(card.organizacao, texto)
    comentario = _registrar(card, Evento.Tipo.COMENTARIO, autor, texto=texto, dados=_dados_das_mencoes(achados))
    comentario.mencionados = _pessoas(achados)
    _avisar_depois_do_commit(
        sinais.card_comentado, card=card, comentario=comentario, mencionados=comentario.mencionados, autor=autor
    )
    return comentario


def _dados_das_mencoes(achados):
    """What the comment keeps about who it names: each name as it was written, and the ids."""
    return {"mencoes": {escrito: [pessoa.pk for pessoa in pessoas] for escrito, pessoas in achados.items()}} if achados else {}


def _pessoas(achados):
    return list({pessoa.pk: pessoa for pessoas in achados.values() for pessoa in pessoas}.values())


def mencionados_que_nao_veem(comentario):
    """Who the comment just saved names but cannot see its card, and so will not hear about it."""
    membros = Membro.objects.filter(
        organizacao=comentario.card.organizacao_id, usuario__in=getattr(comentario, "mencionados", ())
    ).select_related("usuario", "perfil", "organizacao")
    return [
        membro.usuario
        for membro in membros
        if not Card.objects.visiveis_para(membro).filter(pk=comentario.card_id).exists()
    ]


def pode_editar_comentario(membro, comentario):
    """Only its author, while they may still comment: nobody puts words in someone else's mouth."""
    return (
        comentario.autor_id is not None
        and comentario.autor_id == membro.usuario_id
        and membro.pode("cards.comentar")
    )


def pode_apagar_comentario(membro, comentario):
    """Its author, and the organization's admins, who answer for what stays written there."""
    return membro.e_admin or pode_editar_comentario(membro, comentario)


@transaction.atomic
def editar_comentario(comentario, texto):
    """Changes the text of a comment, which then says it was edited. Returns whether it changed."""
    texto = texto.strip()
    if not texto:
        raise ValidationError(_("O comentário está vazio."))
    if texto == comentario.texto:
        return False
    achados, ja_sabiam = mencoes.achar(comentario.card.organizacao, texto), set(comentario.ids_mencionados)
    comentario.texto, comentario.editado_em, comentario.dados = texto, timezone.now(), _dados_das_mencoes(achados)
    comentario.save(update_fields=["texto", "editado_em", "dados"])
    comentario.mencionados = [pessoa for pessoa in _pessoas(achados) if pessoa.pk not in ja_sabiam]
    _avisar_depois_do_commit(
        sinais.comentario_editado,
        card=comentario.card,
        comentario=comentario,
        mencionados=comentario.mencionados,
        autor=comentario.autor,
    )
    return True


@transaction.atomic
def apagar_comentario(comentario, autor):
    """Deletes the comment for good. The timeline keeps a line saying who did it, without the text."""
    card = comentario.card
    comentario.delete()
    return _registrar(card, Evento.Tipo.COMENTARIO_APAGADO, autor)


# Flow links


def _exigir_entrada_a_mao(coluna, autor):
    """Without an author, it is the system that puts the card in: an automation, a request, an email..."""
    if coluna.sem_entrada_a_mao and autor is not None:
        raise ValidationError(_("Na coluna %(coluna)s, os cards não entram à mão.") % {"coluna": coluna.nome})


@transaction.atomic
def vincular_card(card, coluna, autor, *, a_mao=True):
    """Puts the card in the column's flow, at the end of the column. A card can only be in each flow once. A column may
    take no cards by hand: `a_mao=False` says that the author did something else (sent a form) and the card came of it."""
    fluxo = coluna.fluxo
    _exigir_mesma_organizacao(card.organizacao_id, fluxo)
    if Vinculo.objects.filter(card=card, fluxo=fluxo).exists():
        raise ValidationError(_("O card já está no fluxo %(fluxo)s.") % {"fluxo": fluxo})
    if a_mao:
        _exigir_entrada_a_mao(coluna, autor)
    ultima = Vinculo.objects.filter(coluna=coluna).aggregate(ultima=Max("posicao"))["ultima"]
    agora = timezone.now()
    vinculo = Vinculo.objects.create(
        card=card,
        fluxo=fluxo,
        coluna=coluna,
        posicao=0 if ultima is None else ultima + 1,
        entrou_no_fluxo_em=agora,
        entrou_na_coluna_em=agora,
    )
    _registrar(card, Evento.Tipo.VINCULADO, autor, fluxo=fluxo, para_coluna=coluna)
    _avisar_depois_do_commit(
        sinais.card_entrou_na_coluna, card=card, vinculo=vinculo, de_coluna=None, autor=autor
    )
    return vinculo


@transaction.atomic
def mover_card(vinculo, coluna, autor, antes_de=None):
    """Moves the card to the column (in the same flow), right before the `antes_de` flow link (an id); without it,
    or when it is not in the column, the card goes to the end. Using the neighbor rather than an index keeps the
    order right even when the board hides cards with a filter.

    Positions leave gaps between them, so a move seldom touches the column's other cards, which can be thousands.
    Returns True if the card changed columns.
    """
    # one move at a time in each flow: two at once, each opening a gap in the other's column, would wait for each other
    Fluxo.objects.select_for_update(no_key=True).get(pk=coluna.fluxo_id)
    vinculo = Vinculo.objects.select_for_update(of=("self",)).select_related("coluna").get(pk=vinculo.pk)
    if coluna.fluxo_id != vinculo.fluxo_id:
        raise ValidationError(_("A coluna é de outro fluxo."))
    de_coluna = vinculo.coluna
    mudou = de_coluna.pk != coluna.pk
    if mudou:
        _exigir_entrada_a_mao(coluna, autor)

    irmaos = Vinculo.objects.filter(coluna=coluna).exclude(pk=vinculo.pk)
    vizinho = irmaos.filter(pk=antes_de).first() if antes_de else None
    if vizinho is None:
        ultima = irmaos.aggregate(ultima=Max("posicao"))["ultima"]
        vinculo.posicao = 0 if ultima is None else ultima + 1
    else:
        mesma = Q(posicao=vizinho.posicao)  # two cards added at the same time share a position, and the id decides
        anterior = irmaos.filter(Q(posicao__lt=vizinho.posicao) | mesma & Q(pk__lt=vizinho.pk)).last()
        de, ate = anterior.posicao if anterior else -1, vizinho.posicao
        if ate - de < 2:  # no room in between: the neighbor and whatever comes after it step forward
            irmaos.filter(Q(posicao__gt=ate) | mesma & Q(pk__gte=vizinho.pk)).update(posicao=F("posicao") + ESPACO)
            ate += ESPACO
        vinculo.posicao = (de + ate) // 2
    vinculo.coluna = coluna
    if mudou:
        vinculo.entrou_na_coluna_em = timezone.now()
    vinculo.save(update_fields=["coluna", "posicao", "entrou_na_coluna_em"])

    if mudou:
        _registrar(
            vinculo.card, Evento.Tipo.MOVIDO, autor, fluxo_id=vinculo.fluxo_id, de_coluna=de_coluna, para_coluna=coluna
        )
        _avisar_depois_do_commit(
            sinais.card_entrou_na_coluna, card=vinculo.card, vinculo=vinculo, de_coluna=de_coluna, autor=autor
        )
    return mudou


@transaction.atomic
def desvincular_card(vinculo, autor):
    card, fluxo, de_coluna = vinculo.card, vinculo.fluxo, vinculo.coluna
    _registrar(card, Evento.Tipo.DESVINCULADO, autor, fluxo=fluxo, de_coluna=de_coluna)
    vinculo.delete()
    _avisar_depois_do_commit(sinais.card_saiu_do_fluxo, card=card, fluxo=fluxo, de_coluna=de_coluna, autor=autor)


# Tasks

HORA_SEM_DIA = gettext_lazy("Para dizer a hora, escolha também o dia do prazo.")


@transaction.atomic
def criar_tarefa(
    organizacao,
    titulo,
    autor,
    *,
    card=None,
    responsavel=None,
    prazo=None,
    hora=None,
    prioridade=None,
    descricao="",
    privada=False,
    grupo=None,
    tags=(),
    marco=False,
):
    titulo = titulo.strip()
    if not titulo:
        raise ValidationError(_("A tarefa precisa de um título."))
    if hora is not None and prazo is None:
        raise ValidationError(HORA_SEM_DIA)
    if grupo is not None and (card is None or grupo.card_id != card.pk):
        raise ValidationError(_("O grupo é de outro card."))
    _exigir_mesma_organizacao(organizacao.pk, card, *tags)
    _exigir_membros(organizacao.pk, [responsavel])
    tarefa = Tarefa.objects.create(
        organizacao=organizacao,
        card=card,
        titulo=titulo[:200],
        descricao=descricao,
        responsavel=responsavel,
        prazo=prazo,
        hora=hora,
        prioridade=prioridade or Tarefa.Prioridade.NORMAL,
        privada=privada,
        grupo=grupo,
        marco=marco,
        criada_por=autor,
    )
    tarefa.tags.set(tags)
    # a private task's title would show in the card's timeline, which everyone who sees the card reads
    if card is not None and not privada:
        _registrar(card, Evento.Tipo.TAREFA_CRIADA, autor, dados={"titulo": tarefa.titulo})
    _avisar_depois_do_commit(sinais.tarefa_criada, tarefa=tarefa, autor=autor)
    return tarefa


@transaction.atomic
def concluir_tarefa(tarefa, autor):
    if tarefa.concluida:
        return False
    tarefa.concluida_em = timezone.now()
    tarefa.concluida_por = autor
    tarefa.save(update_fields=["concluida_em", "concluida_por"])
    if tarefa.card_id and not tarefa.privada:
        _registrar(tarefa.card, Evento.Tipo.TAREFA_CONCLUIDA, autor, dados={"titulo": tarefa.titulo})
    _avisar_depois_do_commit(sinais.tarefa_concluida, tarefa=tarefa, autor=autor)
    return True


@transaction.atomic
def reabrir_tarefa(tarefa, autor):
    if not tarefa.concluida:
        return False
    tarefa.concluida_em = None
    tarefa.concluida_por = None
    tarefa.save(update_fields=["concluida_em", "concluida_por"])
    if tarefa.card_id and not tarefa.privada:
        _registrar(tarefa.card, Evento.Tipo.TAREFA_REABERTA, autor, dados={"titulo": tarefa.titulo})
    return True


def pode_editar_tarefa(membro, tarefa):
    """Who may change or delete a task they see: whoever may manage tasks, and its creator."""
    return membro.pode("tarefas.gerenciar") or (
        tarefa.criada_por_id is not None and tarefa.criada_por_id == membro.usuario_id
    )


CAMPOS_DA_TAREFA = {"titulo", "descricao", "responsavel", "prazo", "hora", "prioridade", "privada", "grupo", "tags", "marco"}


@transaction.atomic
def editar_tarefa(tarefa, autor, **valores):
    """Changes the given fields and, unless the task is private, records which ones changed in the card's timeline.
    Returns the list of changed fields."""
    desconhecidos = set(valores) - CAMPOS_DA_TAREFA
    if desconhecidos:
        raise TypeError(f"Campos que não se editam por aqui: {', '.join(sorted(desconhecidos))}")
    if "titulo" in valores:
        valores["titulo"] = valores["titulo"].strip()[:200]
        if not valores["titulo"]:
            raise ValidationError(_("A tarefa precisa de um título."))
    if valores.get("prazo", tarefa.prazo) is None:
        # without a day there is no time of day either
        if valores.get("hora") is not None:
            raise ValidationError(HORA_SEM_DIA)
        valores["hora"] = None
    grupo = valores.get("grupo")
    if grupo is not None and grupo.card_id != tarefa.card_id:
        raise ValidationError(_("O grupo é de outro card."))
    # an assignee who left stays on the tasks they had; only a new one has to be a member
    if "responsavel" in valores and valores["responsavel"] != tarefa.responsavel:
        _exigir_membros(tarefa.organizacao_id, [valores["responsavel"]])
    _exigir_mesma_organizacao(tarefa.organizacao_id, *valores.get("tags", []))

    simples = {campo: valor for campo, valor in valores.items() if campo != "tags"}
    antes = {campo: getattr(tarefa, campo) for campo, valor in simples.items() if getattr(tarefa, campo) != valor}
    if "tags" in valores:
        atuais = set(tarefa.tags.values_list("pk", flat=True))
        if atuais != {tag.pk for tag in valores["tags"]}:
            antes["tags"] = atuais
    if not antes:
        return []
    alterados = [campo for campo in valores if campo in antes]
    if "tags" in antes:
        tarefa.tags.set(valores["tags"])
    for campo in set(alterados) - {"tags"}:
        setattr(tarefa, campo, valores[campo])
    # saved even when only the tags changed: whoever keeps the open pages up to date listens to the saving
    tarefa.save(update_fields=set(alterados) - {"tags"} or {"titulo"})
    if tarefa.card_id and not tarefa.privada:
        _registrar(tarefa.card, Evento.Tipo.TAREFA_EDITADA, autor, dados={"titulo": tarefa.titulo, "campos": alterados})
    _avisar_depois_do_commit(sinais.tarefa_editada, tarefa=tarefa, campos=alterados, antes=antes, autor=autor)
    return alterados


def pode_concluir_tarefa(membro, tarefa):
    """Who may complete or reopen a task they see: whoever may manage tasks, and its assignee."""
    return membro.pode("tarefas.gerenciar") or tarefa.responsavel_id == membro.usuario_id


def pode_transformar_em_card(membro, tarefa):
    """Who may turn a task they see into a card: whoever may change the task and create and edit cards. Only an open
    task: a completed one is part of what the card already did."""
    return (
        not tarefa.concluida
        and pode_editar_tarefa(membro, tarefa)
        and membro.pode("cards.criar")
        and membro.pode("cards.editar")
    )


@transaction.atomic
def transformar_em_card(tarefa, membro, *, coluna=None, filho=True):
    """Turns an open task into a card with its title, description, tags and due date, led by its assignee, in the given column
    (of a flow the member sees) or in no flow. With `filho`, it becomes a child of the task's card. The task goes, and
    with it what the modules keep about it. Returns the card.

    A private task, or one of a secret card, becomes a secret card whose team is whoever saw the task. Any other is
    seen, like every card, by whoever sees the flow it goes to."""
    organizacao, autor, pai = tarefa.organizacao, membro.usuario, tarefa.card
    if tarefa.concluida:
        raise ValidationError(_("Só uma tarefa aberta vira card."))
    secreto = tarefa.privada or (pai is not None and pai.secreto)
    if secreto and not organizacao.recursos["cards_secretos"]:
        raise ValidationError(_("Nem todos veem esta tarefa, e a organização desligou os cards secretos."))
    equipe = {tarefa.criada_por} if tarefa.privada else {pai.lider, pai.criado_por, *pai.equipe.all()} if secreto else set()
    da_organizacao = set(Membro.objects.filter(organizacao=organizacao).values_list("usuario_id", flat=True))
    lider = tarefa.responsavel if tarefa.responsavel_id in da_organizacao else None
    equipe = {pessoa for pessoa in equipe if pessoa is not None and pessoa.pk in da_organizacao} - {lider, autor}

    card = criar_card(organizacao, tarefa.titulo, autor, descricao=tarefa.descricao, de_tarefa=True)
    if filho and pai is not None:
        # set here, not above: the line the parent gets is the one about the task, below
        card.card_pai = pai
        card.save(update_fields=["card_pai"])
    tags = list(tarefa.tags.all())
    editar_card(card, autor, lider=lider, equipe=list(equipe), tags=tags, prazo=tarefa.prazo, secreto=secreto)
    if coluna is not None:
        vincular_card(card, coluna, autor)
    pk = tarefa.pk
    prefetch_related_objects([tarefa], "tags")
    tarefa.delete()
    if pai is not None and not tarefa.privada:
        _registrar(pai, Evento.Tipo.TAREFA_VIROU_CARD, autor, dados={"titulo": tarefa.titulo, "numero": card.numero})
    tarefa.pk = pk
    _avisar_depois_do_commit(sinais.tarefa_apagada, tarefa=tarefa, autor=autor)
    return card


@transaction.atomic
def apagar_tarefa(tarefa, autor):
    """Deletes the task for good. What the modules keep about it (how it repeats...) goes with it."""
    pk, card = tarefa.pk, tarefa.card
    # loaded while they are still there, for whoever hears of the task as it was
    prefetch_related_objects([tarefa], "tags")
    tarefa.delete()
    if card is not None and not tarefa.privada:
        _registrar(card, Evento.Tipo.TAREFA_APAGADA, autor, dados={"titulo": tarefa.titulo})
    tarefa.pk = pk
    _avisar_depois_do_commit(sinais.tarefa_apagada, tarefa=tarefa, autor=autor)


def criar_grupo_de_tarefas(card, nome):
    nome = nome.strip()
    if not nome:
        raise ValidationError(_("O grupo precisa de um nome."))
    return GrupoDeTarefas.objects.create(card=card, nome=nome[:80])


@transaction.atomic
def criar_grupo_com_tarefas(card, nome, tarefas, autor):
    """Puts a whole group of tasks on the card, given as dicts with `titulo` and, optionally, `responsavel`, `prazo`
    and `marco`. The timeline gets one line for all of them. In an organization with task groups turned off, the tasks
    go to the card on their own. Returns the tasks."""
    _exigir_membros(card.organizacao_id, [tarefa.get("responsavel") for tarefa in tarefas])
    grupo = criar_grupo_de_tarefas(card, nome) if card.organizacao.recursos["grupos_de_tarefas"] else None
    novas = []
    for dados in tarefas:
        tarefa = Tarefa.objects.create(
            organizacao=card.organizacao,
            card=card,
            grupo=grupo,
            titulo=dados["titulo"].strip()[:200],
            responsavel=dados.get("responsavel"),
            prazo=dados.get("prazo"),
            marco=dados.get("marco", False),
            criada_por=autor,
        )
        _avisar_depois_do_commit(sinais.tarefa_criada, tarefa=tarefa, autor=autor)
        novas.append(tarefa)
    titulos = [tarefa.titulo for tarefa in novas]
    registrar_no_card(card, autor, CRIOU_O_GRUPO, grupo=nome.strip()[:80], tarefas=", ".join(titulos[:10]) + (" (…)" if titulos[10:] else ""))
    return novas


def renomear_grupo_de_tarefas(grupo, nome):
    nome = nome.strip()
    if not nome:
        raise ValidationError(_("O grupo precisa de um nome."))
    grupo.nome = nome[:80]
    grupo.save(update_fields=["nome"])
    return grupo


def apagar_grupo_de_tarefas(grupo):
    """Deletes the group; its tasks stay on the card, without a group."""
    grupo.delete()


def apagar_tag(tag, *, por=None):
    tag.delete()
    auditoria.registrar(tag.organizacao, auditoria.Acao.TAG_APAGADA, por, tag=tag.nome)


def configurar_fluxo(form, colunas, *, por=None):
    """Saves the flow settings form and its column formset, and logs which settings changed."""
    fluxo = form.instance
    nome_antes = Fluxo.objects.values_list("nome", flat=True).get(pk=fluxo.pk)
    campos = [*form.changed_data, *(["colunas"] if colunas.has_changed() else [])]
    form.save()
    colunas.save()
    if campos:
        auditoria.registrar(
            fluxo.organizacao,
            auditoria.Acao.FLUXO_CONFIGURADO,
            por,
            fluxo=fluxo.nome,
            nome_antes=nome_antes if nome_antes != fluxo.nome else "",
            campos=campos,
        )
    return fluxo


def favoritar_fluxo(fluxo, usuario):
    """Puts the flow among the person's favorites, at the top of their side menu, or takes it out. Returns whether it
    is one now. It is the person's own arrangement: nobody else sees it, and it is not logged."""
    if fluxo.favoritado_por.filter(pk=usuario.pk).exists():
        fluxo.favoritado_por.remove(usuario)
        return False
    fluxo.favoritado_por.add(usuario)
    return True


def escolher_modulos_do_fluxo(fluxo, desligados, *, por=None):
    """Turns off in this flow only the given modules (codes of modules that can be turned off per flow), and on the
    others; their data stays."""
    desligados = sorted(set(desligados))
    if desligados == sorted(fluxo.modulos_desligados or []):
        return fluxo
    fluxo.modulos_desligados = desligados
    fluxo.save(update_fields=["modulos_desligados"])
    auditoria.registrar(
        fluxo.organizacao, auditoria.Acao.FLUXO_CONFIGURADO, por, fluxo=fluxo.nome, nome_antes="", campos=["modulos"]
    )
    return fluxo


def criar_tag(organizacao, nome, cor=Tag.Cor.CINZA):
    nome = nome.strip()
    if not nome:
        raise ValidationError(_("A tag precisa de um nome."))
    tag, _criada = Tag.objects.get_or_create(organizacao=organizacao, nome__iexact=nome, defaults={"nome": nome, "cor": cor})
    return tag
