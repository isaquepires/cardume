"""Version 1 of the REST API. Every change goes through the same services as the pages, so it writes the same
timeline lines, notifies the same people and sets off the same automations."""

from django.db import transaction
from django.db.models import F
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _

from organizacoes.models import Membro
from trabalho import consultas, servicos
from trabalho.busca import filtro_de_cards
from trabalho.forms import CardForm, TarefaDoCardForm
from trabalho.models import Card, Coluna, Evento, Fluxo, Tag, Tarefa, Vinculo

from . import dados
from .acesso import Erro, campos_aceitos, com_chave, corpo, erros_do_formulario, exigir, numero, paginar, resposta

CAMPOS_DO_CARD = ("titulo", "descricao", "prazo", "lider", "equipe", "tags", "secreto")
CAMPOS_DA_TAREFA = ("titulo", "descricao", "responsavel", "prazo", "hora", "prioridade", "privada", "grupo", "tags", "marco")


def _inteiro(valor, nome):
    """A whole number sent in the body; a 400 that names the field otherwise."""
    if isinstance(valor, int) and not isinstance(valor, bool):
        return valor
    if isinstance(valor, str) and valor.isdigit():
        return int(valor)
    raise Erro(400, "dados_invalidos", _("Confira os campos."), {nome: [_("Precisa ser um número.")]})


def _nao_achou(nome, mensagem):
    return Erro(400, "dados_invalidos", _("Confira os campos."), {nome: [mensagem]})


def _pessoa_do_filtro(texto, membro):
    """The "lider" and "responsavel" filters: a person's id, "eu" for whoever owns the key, "nenhum" for nobody."""
    if texto == "eu":
        return membro.usuario_id
    if texto == "nenhum":
        return None
    return numero(texto, "pessoa")


def _fluxos(membro):
    return Fluxo.objects.visiveis_para(membro).select_related("organizacao").prefetch_related("colunas__responsavel")


def _ids_dos_fluxos(membro):
    return set(Fluxo.objects.visiveis_para(membro).values_list("pk", flat=True))


def _coluna_visivel(membro, valor):
    coluna = (
        Coluna.objects.filter(pk=_inteiro(valor, "coluna"), fluxo__in=Fluxo.objects.visiveis_para(membro))
        .select_related("fluxo")
        .first()
    )
    if coluna is None:
        raise _nao_achou("coluna", _("Coluna não encontrada, ou num fluxo que você não vê."))
    return coluna


def _card_em_json(request, membro, pk):
    # without the visibility filter: whoever just changed the card may have made it secret
    return dados.card(dados.com_relacoes(Card.objects).get(pk=pk), request.build_absolute_uri, _ids_dos_fluxos(membro))


def _tarefas(membro):
    return (
        Tarefa.objects.visiveis_para(membro)
        .select_related("card", "grupo", "responsavel", "concluida_por", "criada_por")
        .prefetch_related("tags")
    )


def _validar_card(organizacao, valores, card=None):
    """Checks the fields with the card page's own form and returns the clean values of those sent."""
    if "secreto" in valores and not organizacao.recursos["cards_secretos"]:
        raise Erro(400, "recurso_desligado", _("Os cards secretos estão desligados na organização."))
    if card is not None:
        inicial = CardForm(organizacao=organizacao, card=card).initial
    else:
        inicial = {"titulo": "", "descricao": "", "lider": None, "equipe": [], "tags": [], "prazo": None}
    form = CardForm(data={**inicial, **valores}, organizacao=organizacao, card=card)
    if not form.is_valid():
        raise Erro(400, "dados_invalidos", _("Confira os campos."), erros_do_formulario(form))
    return {campo: form.cleaned_data[campo] for campo in valores}


@com_chave()
def inicio(request, organizacao, membro, chave):
    def endereco(nome):
        return request.build_absolute_uri(reverse(f"api:{nome}", args=[organizacao.slug]))

    return resposta(
        {
            "organizacao": {"slug": organizacao.slug, "nome": organizacao.nome},
            "pessoa": dados.pessoa(membro.usuario),
            "chave": {"nome": chave.nome, "somente_leitura": chave.somente_leitura, "expira_em": chave.expira_em},
            "permissoes": sorted(membro.permissoes),
            "enderecos": {nome: endereco(nome) for nome in ("fluxos", "cards", "tarefas", "tags", "pessoas")},
        }
    )


@com_chave()
def fluxos(request, organizacao, membro, chave):
    consulta = _fluxos(membro).order_by("nome", "pk")
    if request.GET.get("arquivados") != "1":
        consulta = consulta.filter(arquivado=False)
    return resposta(paginar(request, consulta, lambda objeto: dados.fluxo(objeto, request.build_absolute_uri)))


@com_chave()
def fluxo(request, organizacao, membro, chave, pk):
    return resposta(dados.fluxo(get_object_or_404(_fluxos(membro), pk=pk), request.build_absolute_uri))


def _filtrar_cards(request, membro, consulta):
    filtros = request.GET
    visiveis = _ids_dos_fluxos(membro)
    if (fluxo_id := numero(filtros.get("fluxo"), "fluxo")) is not None:
        # a flow the person does not see filters out everything, so it tells nothing about who is in it
        consulta = consulta.filter(vinculos__fluxo_id=fluxo_id) if fluxo_id in visiveis else consulta.none()
    if (coluna_id := numero(filtros.get("coluna"), "coluna")) is not None:
        consulta = consulta.filter(vinculos__coluna_id=coluna_id, vinculos__fluxo_id__in=visiveis)
    if status := filtros.get("status"):
        if status not in Card.Status.values:
            raise Erro(400, "parametro_invalido", _("status precisa ser um de: %(valores)s.") % {
                "valores": ", ".join(Card.Status.values)
            })
        consulta = consulta.filter(status=status)
    if (tag_id := numero(filtros.get("tag"), "tag")) is not None:
        consulta = consulta.filter(tags__id=tag_id)
    if filtros.get("lider"):
        consulta = consulta.filter(lider_id=_pessoa_do_filtro(filtros["lider"], membro))
    if desde := filtros.get("atualizados_desde"):
        quando = parse_datetime(desde)
        if quando is None:
            raise Erro(400, "parametro_invalido", _("atualizados_desde precisa ser uma data e hora ISO 8601."))
        if timezone.is_naive(quando):
            quando = timezone.make_aware(quando)
        consulta = consulta.filter(atualizado_em__gte=quando)
    if busca := filtros.get("busca", "").strip():
        consulta = consulta.filter(filtro_de_cards(busca, "titulo"))
    return consulta.distinct()


@com_chave(metodos=("GET", "POST"))
def cards(request, organizacao, membro, chave):
    if request.method == "GET":
        consulta = _filtrar_cards(request, membro, dados.com_relacoes(Card.objects.visiveis_para(membro)))
        visiveis = _ids_dos_fluxos(membro)
        return resposta(
            paginar(request, consulta.order_by("-atualizado_em", "-numero"), lambda c: dados.card(c, request.build_absolute_uri, visiveis))
        )

    exigir(membro, "cards.criar")
    valores = corpo(request)
    campos_aceitos(valores, ("coluna", "card_pai", *CAMPOS_DO_CARD))
    coluna = _coluna_visivel(membro, valores.pop("coluna")) if valores.get("coluna") is not None else None
    card_pai = None
    if valores.get("card_pai") is not None:
        if not organizacao.recursos["cards_filhos"]:
            raise Erro(400, "recurso_desligado", _("Os cards filhos estão desligados na organização."))
        card_pai = Card.objects.visiveis_para(membro).filter(numero=_inteiro(valores["card_pai"], "card_pai")).first()
        if card_pai is None:
            raise _nao_achou("card_pai", _("Card não encontrado."))
    valores.pop("card_pai", None)
    valores.pop("coluna", None)
    extras = sorted(set(valores) - {"titulo", "descricao"})
    if extras:
        # the quick form on the board takes only a title: the other fields are an edit
        exigir(membro, "cards.editar")
    limpos = _validar_card(organizacao, {"titulo": valores.get("titulo"), **valores})
    with transaction.atomic():
        card = servicos.criar_card(
            organizacao,
            limpos["titulo"],
            membro.usuario,
            coluna=coluna,
            descricao=limpos.get("descricao", ""),
            card_pai=card_pai,
        )
        if extras:
            servicos.editar_card(card, membro.usuario, **{campo: limpos[campo] for campo in extras})
    return resposta(_card_em_json(request, membro, card.pk), status=201)


@com_chave(metodos=("GET", "PATCH", "DELETE"))
def card(request, organizacao, membro, chave, numero):
    objeto = get_object_or_404(dados.com_relacoes(Card.objects.visiveis_para(membro)), numero=numero)
    if request.method == "GET":
        return resposta(dados.card(objeto, request.build_absolute_uri, _ids_dos_fluxos(membro)))
    if request.method == "DELETE":
        if not servicos.pode_apagar_card(membro, objeto):
            raise Erro(
                403,
                "sem_permissao",
                _("Só quem tem permissão para apagar cards, ou quem criou o card enquanto ninguém mais mexeu nele, faz isso."),
            )
        servicos.apagar_card(objeto, membro.usuario)
        return HttpResponse(status=204)

    exigir(membro, "cards.editar")
    valores = corpo(request)
    campos_aceitos(valores, (*CAMPOS_DO_CARD, "status"))
    status = valores.pop("status", None)
    if status is not None and status not in Card.Status.values:
        raise _nao_achou("status", _("Precisa ser um de: %(valores)s.") % {"valores": ", ".join(Card.Status.values)})
    limpos = _validar_card(organizacao, valores, card=objeto) if valores else {}
    with transaction.atomic():
        if limpos:
            servicos.editar_card(objeto, membro.usuario, **limpos)
        if status is not None:
            servicos.alterar_status(objeto, status, membro.usuario)
    return resposta(_card_em_json(request, membro, objeto.pk))


@com_chave(metodos=("POST",))
def duplicar(request, organizacao, membro, chave, numero):
    """Creates a copy of the card, in the same columns or, with "coluna", in that one."""
    exigir(membro, "cards.criar")
    exigir(membro, "cards.editar")
    objeto = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    valores = corpo(request)
    campos_aceitos(valores, ("titulo", "coluna", "pessoas", "tarefas", "prazos"))
    titulo = valores.get("titulo", objeto.titulo)
    if not isinstance(titulo, str):
        raise _nao_achou("titulo", _("Precisa ser um texto."))
    opcoes = {nome: valores[nome] for nome in ("pessoas", "tarefas", "prazos") if nome in valores}
    for nome, valor in opcoes.items():
        if not isinstance(valor, bool):
            raise _nao_achou(nome, _("Precisa ser true ou false."))
    if valores.get("coluna") is not None:
        colunas = [_coluna_visivel(membro, valores["coluna"])]
    else:
        colunas = consultas.colunas_do_card(membro, objeto)
    copia = servicos.duplicar_card(objeto, membro, titulo, colunas=colunas, **opcoes)
    return resposta(_card_em_json(request, membro, copia.pk), status=201)


@com_chave(metodos=("POST",))
def mover(request, organizacao, membro, chave, numero):
    """Moves the card to a column of a flow it is in; with "antes_de", right before that card of the column."""
    exigir(membro, "cards.editar")
    objeto = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    valores = corpo(request)
    campos_aceitos(valores, ("coluna", "antes_de"))
    coluna = _coluna_visivel(membro, valores.get("coluna"))
    vinculo = objeto.vinculos.filter(fluxo_id=coluna.fluxo_id).first()
    if vinculo is None:
        raise Erro(400, "fora_do_fluxo", _("O card não está no fluxo desta coluna."))
    antes_de = None
    if valores.get("antes_de") is not None:
        vizinho = Vinculo.objects.filter(
            coluna=coluna,
            card__numero=_inteiro(valores["antes_de"], "antes_de"),
            card__in=Card.objects.visiveis_para(membro),
        ).first()
        if vizinho is None:
            raise _nao_achou("antes_de", _("Esse card não está nesta coluna."))
        antes_de = vizinho.pk
    servicos.mover_card(vinculo, coluna, membro.usuario, antes_de=antes_de)
    return resposta(_card_em_json(request, membro, objeto.pk))


@com_chave(metodos=("GET", "POST"))
def comentarios(request, organizacao, membro, chave, numero):
    objeto = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    if request.method == "GET":
        consulta = objeto.eventos.filter(tipo=Evento.Tipo.COMENTARIO).select_related("autor").order_by("quando", "pk")
        return resposta(paginar(request, consulta, dados.comentario))

    exigir(membro, "cards.comentar")
    valores = corpo(request)
    campos_aceitos(valores, ("texto",))
    if not isinstance(valores.get("texto"), str):
        raise _nao_achou("texto", _("O comentário precisa de um texto."))
    return resposta(dados.comentario(servicos.comentar(objeto, membro.usuario, valores["texto"])), status=201)


@com_chave(metodos=("GET", "PATCH", "DELETE"))
def comentario(request, organizacao, membro, chave, numero, pk):
    objeto = get_object_or_404(
        Evento.objects.select_related("autor", "card"),
        pk=pk,
        tipo=Evento.Tipo.COMENTARIO,
        card__numero=numero,
        card__in=Card.objects.visiveis_para(membro),
    )
    if request.method == "DELETE":
        if not servicos.pode_apagar_comentario(membro, objeto):
            raise Erro(403, "sem_permissao", _("Só quem comentou, ou um administrador, apaga o comentário."))
        servicos.apagar_comentario(objeto, membro.usuario)
        return HttpResponse(status=204)
    if request.method == "PATCH":
        if not servicos.pode_editar_comentario(membro, objeto):
            raise Erro(403, "sem_permissao", _("Só quem comentou muda o comentário."))
        valores = corpo(request)
        campos_aceitos(valores, ("texto",))
        if not isinstance(valores.get("texto"), str):
            raise _nao_achou("texto", _("O comentário precisa de um texto."))
        servicos.editar_comentario(objeto, valores["texto"])
    return resposta(dados.comentario(objeto))


def _ordenar_tarefas(consulta):
    return consulta.order_by(
        F("concluida_em").desc(nulls_first=True),
        F("prazo").asc(nulls_last=True),
        F("hora").asc(nulls_last=True),
        "-prioridade",
        "pk",
    )


def _validar_tarefa(organizacao, valores, card):
    """The values of a task sent in the body, checked by the pages' own form."""
    if valores.get("privada") and not organizacao.recursos["tarefas_privadas"]:
        raise Erro(400, "recurso_desligado", _("As tarefas privadas estão desligadas na organização."))
    if valores.get("grupo") is not None and not organizacao.recursos["grupos_de_tarefas"]:
        raise Erro(400, "recurso_desligado", _("Os grupos de tarefas estão desligados na organização."))
    if valores.get("marco") and not organizacao.recursos["marcos"]:
        raise Erro(400, "recurso_desligado", _("Os marcos de entrega estão desligados na organização."))
    if valores.get("hora") and not organizacao.recursos["hora_nas_tarefas"]:
        raise Erro(400, "recurso_desligado", _("A hora nas tarefas está desligada na organização."))
    if valores.get("tags") and not organizacao.recursos["tags_em_tarefas"]:
        raise Erro(400, "recurso_desligado", _("As tags em tarefas estão desligadas na organização."))
    descricao = valores.get("descricao") or ""
    if not isinstance(descricao, str):
        raise _nao_achou("descricao", _("Precisa ser um texto."))
    form = TarefaDoCardForm(data=valores, organizacao=organizacao, card=card)
    if not form.is_valid():
        raise Erro(400, "dados_invalidos", _("Confira os campos."), erros_do_formulario(form))
    # an organization without tags has no such field in the form
    if valores.get("tags") and "tags" not in form.fields:
        raise _nao_achou("tags", _("Tag não encontrada."))
    return {"tags": [], "hora": None, **form.cleaned_data, "descricao": descricao}


@com_chave(metodos=("GET", "POST"))
def tarefas_do_card(request, organizacao, membro, chave, numero):
    objeto = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    if request.method == "GET":
        return resposta(paginar(request, _ordenar_tarefas(_tarefas(membro).filter(card=objeto)), dados.tarefa))

    exigir(membro, "tarefas.gerenciar")
    valores = corpo(request)
    campos_aceitos(valores, CAMPOS_DA_TAREFA)
    limpos = _validar_tarefa(organizacao, {"prioridade": Tarefa.Prioridade.NORMAL, **valores}, objeto)
    tarefa = servicos.criar_tarefa(
        organizacao,
        limpos["titulo"],
        membro.usuario,
        card=objeto,
        responsavel=limpos["responsavel"],
        prazo=limpos["prazo"],
        hora=limpos["hora"],
        prioridade=limpos["prioridade"],
        descricao=limpos["descricao"],
        privada=limpos["privada"],
        grupo=limpos["grupo"],
        tags=limpos["tags"],
        marco=limpos["marco"],
    )
    return resposta(dados.tarefa(_tarefas(membro).get(pk=tarefa.pk)), status=201)


@com_chave()
def tarefas(request, organizacao, membro, chave):
    consulta = _tarefas(membro)
    filtros = request.GET
    if filtros.get("responsavel"):
        consulta = consulta.filter(responsavel_id=_pessoa_do_filtro(filtros["responsavel"], membro))
    if filtros.get("concluidas") in ("0", "1"):
        consulta = consulta.filter(concluida_em__isnull=filtros["concluidas"] == "0")
    if filtros.get("marcos") in ("0", "1"):
        consulta = consulta.filter(marco=filtros["marcos"] == "1")
    if (card_numero := numero(filtros.get("card"), "card")) is not None:
        consulta = consulta.filter(card__numero=card_numero)
    if (tag_id := numero(filtros.get("tag"), "tag")) is not None:
        consulta = consulta.filter(tags=tag_id)
    return resposta(paginar(request, _ordenar_tarefas(consulta), dados.tarefa))


@com_chave(metodos=("GET", "PATCH", "DELETE"))
def tarefa(request, organizacao, membro, chave, pk):
    objeto = get_object_or_404(_tarefas(membro), pk=pk)
    if request.method == "GET":
        return resposta(dados.tarefa(objeto))
    if request.method == "DELETE":
        _exigir_edicao_da_tarefa(membro, objeto)
        servicos.apagar_tarefa(objeto, membro.usuario)
        return HttpResponse(status=204)

    valores = corpo(request)
    campos_aceitos(valores, (*CAMPOS_DA_TAREFA, "concluida"))
    muda_a_conclusao, concluida = "concluida" in valores, valores.pop("concluida", None)
    if muda_a_conclusao:
        if not isinstance(concluida, bool):
            raise _nao_achou("concluida", _("Precisa ser true ou false."))
        # as on the pages: without "tarefas.gerenciar", only the tasks assigned to the person
        if not membro.pode("tarefas.gerenciar") and objeto.responsavel_id != membro.usuario_id:
            raise Erro(403, "sem_permissao", _("Só quem é responsável pela tarefa, ou quem gerencia tarefas, muda isso."))
    with transaction.atomic():
        if valores:
            _exigir_edicao_da_tarefa(membro, objeto)
            # `prazo` only for a new time of day to have its day
            obrigatorios = {"titulo": objeto.titulo, "prioridade": objeto.prioridade, "prazo": objeto.prazo}
            limpos = _validar_tarefa(organizacao, {**obrigatorios, **valores}, objeto.card)
            servicos.editar_tarefa(objeto, membro.usuario, **{campo: limpos[campo] for campo in valores})
        if muda_a_conclusao:
            mudar = servicos.concluir_tarefa if concluida else servicos.reabrir_tarefa
            mudar(objeto, membro.usuario)
    # answered as it is now, even when the change took it out of the person's sight (given to someone else)
    objeto.refresh_from_db()
    return resposta(dados.tarefa(objeto))


@com_chave(metodos=("POST",))
def virar_card(request, organizacao, membro, chave, pk):
    """Turns the task into a card, in the given column or in no flow, and answers with the card."""
    objeto = get_object_or_404(_tarefas(membro), pk=pk)
    if not organizacao.recursos["tarefa_vira_card"]:
        raise Erro(400, "recurso_desligado", _("Transformar tarefas em cards está desligado na organização."))
    exigir(membro, "cards.criar")
    exigir(membro, "cards.editar")
    _exigir_edicao_da_tarefa(membro, objeto)
    valores = corpo(request)
    campos_aceitos(valores, ("coluna", "filho"))
    filho = valores.get("filho", objeto.card_id is not None and organizacao.recursos["cards_filhos"])
    if not isinstance(filho, bool):
        raise _nao_achou("filho", _("Precisa ser true ou false."))
    if filho and objeto.card_id is None:
        raise _nao_achou("filho", _("A tarefa não está em nenhum card."))
    if filho and not organizacao.recursos["cards_filhos"]:
        raise Erro(400, "recurso_desligado", _("Os cards filhos estão desligados na organização."))
    coluna = _coluna_visivel(membro, valores["coluna"]) if valores.get("coluna") is not None else None
    card = servicos.transformar_em_card(objeto, membro, coluna=coluna, filho=filho)
    return resposta(_card_em_json(request, membro, card.pk), status=201)


def _exigir_edicao_da_tarefa(membro, tarefa):
    if not servicos.pode_editar_tarefa(membro, tarefa):
        raise Erro(403, "sem_permissao", _("Só quem criou a tarefa, ou quem gerencia tarefas, muda isso."))


@com_chave()
def tags(request, organizacao, membro, chave):
    return resposta(paginar(request, Tag.objects.filter(organizacao=organizacao).order_by("nome", "pk"), dados.tag))


@com_chave()
def pessoas(request, organizacao, membro, chave):
    """The organization's people, to fill "lider", "equipe" and "responsavel"; emails only for admins."""

    def converter(outro):
        item = {**dados.pessoa(outro.usuario), "papel": outro.papel}
        if membro.e_admin:
            item["email"] = outro.usuario.email
        return item

    consulta = Membro.objects.filter(organizacao=organizacao).select_related("usuario").order_by("usuario__nome", "pk")
    return resposta(paginar(request, consulta, converter))
