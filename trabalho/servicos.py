"""The rules of the work. Every state change to flows, cards and tasks goes through here.

Each function runs in a transaction, writes the Evento to the card's timeline and, after the commit, fires the
matching domain signal (see sinais.py). The pages, the future API and the automations all call these same functions.
"""

from contextlib import contextmanager
from contextvars import ContextVar, copy_context

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from organizacoes import auditoria
from organizacoes.models import Membro

from . import sinais
from .models import Card, Coluna, Evento, Fluxo, GrupoDeTarefas, Tag, Tarefa, Vinculo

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


@transaction.atomic
def criar_fluxo(organizacao, nome, autor, *, colunas=None, descricao="", privado=False):
    """Creates the flow with the columns in the given order. `colunas` are names, or dicts with `nome` and optionally
    `tipo`, `limite_wip` and `tempo_estimado_horas` (as flow templates give them); a column without a type is the
    intake one when it comes first, the done one when it comes last and an in-progress one otherwise."""
    colunas = [coluna if isinstance(coluna, dict) else {"nome": coluna} for coluna in (colunas or colunas_padrao())]
    colunas = [{**coluna, "nome": str(coluna["nome"]).strip()} for coluna in colunas if str(coluna["nome"]).strip()]
    if not colunas:
        raise ValidationError(_("O fluxo precisa de pelo menos uma coluna."))
    if any(coluna.get("tipo") not in (None, *Coluna.Tipo.values) for coluna in colunas):
        raise ValidationError(_("Tipo de coluna inválido."))
    fluxo = Fluxo.objects.create(
        organizacao=organizacao, nome=nome.strip(), descricao=descricao, privado=privado, criado_por=autor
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
        )
    if privado and autor is not None:
        fluxo.membros.add(autor)
    auditoria.registrar(organizacao, auditoria.Acao.FLUXO_CRIADO, autor, fluxo=fluxo.nome)
    return fluxo


# Cards


@transaction.atomic
def criar_card(organizacao, titulo, autor, *, coluna=None, descricao="", card_pai=None):
    """Creates the card with the organization's next number and, when a column is given, puts it in that column's flow."""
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
    _registrar(card, Evento.Tipo.CRIADO, autor)
    if card_pai is not None:
        _registrar(card_pai, Evento.Tipo.CARD_FILHO, autor, dados={"numero": card.numero, "titulo": card.titulo})
    _avisar_depois_do_commit(sinais.card_criado, card=card, autor=autor)
    if coluna is not None:
        vincular_card(card, coluna, autor)
    return card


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


def registrar_no_card(card, autor, frase, **valores):
    """For modules: writes a line of their own in the card's timeline. `frase` follows the author's name ("sent an
    email to the contacts: %(assunto)s."), untranslated (gettext_noop), and the timeline shows it in each reader's
    language; `valores` fill it and must be ready for JSON."""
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
    antigo = card.status
    if antigo == status:
        return False
    card.status = status
    card.finalizado_em = None if status == Card.Status.ATIVO else timezone.now()
    card.save(update_fields=["status", "finalizado_em", "atualizado_em"])
    _registrar(card, Evento.Tipo.STATUS, autor, dados={"de": antigo, "para": status})
    _avisar_depois_do_commit(sinais.status_alterado, card=card, de=antigo, para=status, autor=autor)
    return True


@transaction.atomic
def comentar(card, autor, texto):
    texto = texto.strip()
    if not texto:
        raise ValidationError(_("O comentário está vazio."))
    comentario = _registrar(card, Evento.Tipo.COMENTARIO, autor, texto=texto)
    _avisar_depois_do_commit(sinais.card_comentado, card=card, comentario=comentario, autor=autor)
    return comentario


# Flow links


@transaction.atomic
def vincular_card(card, coluna, autor):
    """Puts the card in the column's flow, at the end of the column. A card can only be in each flow once."""
    fluxo = coluna.fluxo
    _exigir_mesma_organizacao(card.organizacao_id, fluxo)
    if Vinculo.objects.filter(card=card, fluxo=fluxo).exists():
        raise ValidationError(_("O card já está no fluxo %(fluxo)s.") % {"fluxo": fluxo})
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

    Reorders the cards in the target column. Returns True if the card changed columns.
    """
    vinculo = Vinculo.objects.select_for_update().select_related("coluna").get(pk=vinculo.pk)
    if coluna.fluxo_id != vinculo.fluxo_id:
        raise ValidationError(_("A coluna é de outro fluxo."))
    irmaos = list(
        Vinculo.objects.select_for_update()
        .filter(coluna=coluna)
        .exclude(pk=vinculo.pk)
        .order_by("posicao", "id")
    )
    indice = next((i for i, irmao in enumerate(irmaos) if irmao.pk == antes_de), len(irmaos))
    de_coluna = vinculo.coluna
    mudou = de_coluna.pk != coluna.pk

    irmaos.insert(indice, vinculo)
    for posicao, item in enumerate(irmaos):
        item.posicao = posicao
    Vinculo.objects.bulk_update([v for v in irmaos if v.pk != vinculo.pk], ["posicao"])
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


@transaction.atomic
def criar_tarefa(
    organizacao,
    titulo,
    autor,
    *,
    card=None,
    responsavel=None,
    prazo=None,
    prioridade=None,
    descricao="",
    privada=False,
    grupo=None,
):
    titulo = titulo.strip()
    if not titulo:
        raise ValidationError(_("A tarefa precisa de um título."))
    if grupo is not None and (card is None or grupo.card_id != card.pk):
        raise ValidationError(_("O grupo é de outro card."))
    _exigir_mesma_organizacao(organizacao.pk, card)
    _exigir_membros(organizacao.pk, [responsavel])
    tarefa = Tarefa.objects.create(
        organizacao=organizacao,
        card=card,
        titulo=titulo[:200],
        descricao=descricao,
        responsavel=responsavel,
        prazo=prazo,
        prioridade=prioridade or Tarefa.Prioridade.NORMAL,
        privada=privada,
        grupo=grupo,
        criada_por=autor,
    )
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


def criar_grupo_de_tarefas(card, nome):
    nome = nome.strip()
    if not nome:
        raise ValidationError(_("O grupo precisa de um nome."))
    return GrupoDeTarefas.objects.create(card=card, nome=nome[:80])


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
