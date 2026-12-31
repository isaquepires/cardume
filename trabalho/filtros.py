"""The filters of a flow's views (the board, the list, the modules' own) and of the page with all the cards: what the
page's address asks for, the query for it, and the ones people keep with a name."""

from datetime import timedelta
from urllib.parse import urlencode

from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import QueryDict
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from . import status as situacao
from .busca import filtro_de_cards
from .forms import equipes_da_organizacao, pessoas_da_organizacao
from .models import Card, FiltroSalvo, Fluxo, Tag

EU, SEM = "eu", "sem"
DA_EQUIPE = "equipe-"  # before a team's id, where a person's could be
ATRASADOS, SEMANA = "atrasados", "semana"
PRAZOS = [
    (ATRASADOS, gettext_lazy("Atrasados")),
    (SEMANA, gettext_lazy("Vencem nos próximos 7 dias")),
    (SEM, gettext_lazy("Sem prazo")),
]
TODOS = "todos"
CHAVES = ("q", "fluxo", "tag", "lider", "status", "prazo")
MAXIMO_POR_LUGAR = 30


def _pk(valor):
    """The id in a filter, or None: an address can bring anything."""
    return int(valor) if valor.isdecimal() and len(valor) < 10 else None


def ler(dados, de_todos=False):
    """The filters in a query string. A flow's views leave the canceled cards out unless asked (`cancelados`); the page of
    all the cards (`de_todos`) starts with the open ones, and can also filter by flow."""
    filtros = {chave: dados.get(chave, "").strip() for chave in CHAVES}
    filtros["cancelados"] = not de_todos and dados.get("cancelados") == "1"
    if filtros["status"] not in dict(situacao.PARA_PROCURAR):
        filtros["status"] = (TODOS if filtros["status"] == TODOS else situacao.EM_ABERTO) if de_todos else ""
    if filtros["prazo"] not in dict(PRAZOS):
        filtros["prazo"] = ""
    if filtros["lider"] not in (EU, SEM) and _pk(filtros["lider"].removeprefix(DA_EQUIPE)) is None:
        filtros["lider"] = ""
    if _pk(filtros["tag"]) is None:
        filtros["tag"] = ""
    if not de_todos or (filtros["fluxo"] != SEM and _pk(filtros["fluxo"]) is None):
        filtros["fluxo"] = ""
    return filtros


def filtrando(filtros, de_todos=False):
    """Whether they narrow the cards beyond where the page starts."""
    inicial = ler(QueryDict(), de_todos)
    return any(filtros[chave] != inicial[chave] for chave in CHAVES)


def consulta(filtros, de_todos=False):
    """The filters as a query string with nothing else in it: what is kept of them."""
    inicial = ler(QueryDict(), de_todos)
    return urlencode({chave: "1" if valor is True else valor for chave, valor in filtros.items() if valor != inicial[chave]})


def aplicar(filtros, consulta, membro, card=""):
    """The query with the filters on. `card` is the path from its model to the card ("card__")."""

    def q(**condicoes):
        return Q(**{f"{card}{campo}": valor for campo, valor in condicoes.items()})

    hoje = timezone.localdate()
    if filtros["q"]:
        campos = ("titulo",) if card else ("titulo", "descricao")
        consulta = consulta.filter(filtro_de_cards(filtros["q"], *campos, card=card))
    if filtros["fluxo"] == SEM:
        consulta = consulta.filter(q(vinculos__isnull=True))
    elif filtros["fluxo"]:
        # a flow the person does not see leaves no card, so it tells nothing about who is in it
        visiveis = Fluxo.objects.visiveis_para(membro).filter(pk=_pk(filtros["fluxo"]))
        consulta = consulta.filter(q(vinculos__fluxo__in=visiveis))
    if filtros["tag"]:
        consulta = consulta.filter(q(tags=_pk(filtros["tag"])))
    if filtros["lider"] == SEM:
        consulta = consulta.filter(q(lider__isnull=True))
    elif filtros["lider"].startswith(DA_EQUIPE):
        equipe = equipes_da_organizacao(membro.organizacao).filter(pk=_pk(filtros["lider"].removeprefix(DA_EQUIPE)))
        consulta = consulta.filter(q(lider__in=equipe.values("pessoas")))
    elif filtros["lider"]:
        consulta = consulta.filter(q(lider=membro.usuario_id if filtros["lider"] == EU else _pk(filtros["lider"])))
    if filtros["prazo"] == ATRASADOS:
        consulta = consulta.filter(q(prazo__lt=hoje, status__in=Card.ABERTOS))
    elif filtros["prazo"] == SEMANA:
        consulta = consulta.filter(q(prazo__range=(hoje, hoje + timedelta(days=7))))
    elif filtros["prazo"] == SEM:
        consulta = consulta.filter(q(prazo__isnull=True))
    if filtros["status"] and filtros["status"] != TODOS:
        consulta = consulta.filter(situacao.filtro(filtros["status"], card))
    elif not filtros["status"] and not filtros["cancelados"]:
        consulta = consulta.exclude(q(status=Card.Status.CANCELADO))
    return consulta


def filtrar(request, vinculos, membro):
    """For every view of a flow: its links with the filters in the address on, and those filters, for `para_a_pagina`."""
    pedidos = ler(request.GET)
    return aplicar(pedidos, vinculos, membro, card="card__"), pedidos


def para_a_pagina(membro, filtros, fluxo=None, manter=()):
    """What the filters' form and the menu of saved ones show, for the page's context. `manter` are the (name, value)
    pairs of the address that the view needs besides the filters (the list's order, the chart's window)."""
    organizacao, de_todos = membro.organizacao, fluxo is None
    lideres, equipes = pessoas_da_organizacao(organizacao), list(equipes_da_organizacao(organizacao))
    for equipe in equipes:
        equipe.valor = f"{DA_EQUIPE}{equipe.pk}"
    escolhido, da_equipe = filtros["lider"], filtros["lider"].startswith(DA_EQUIPE)
    pagina = {
        "filtros": filtros,
        "filtrando": filtrando(filtros, de_todos),
        "filtros_em_uso": filtrando({**filtros, "q": ""}, de_todos) or filtros["cancelados"],
        "tags": Tag.objects.filter(organizacao=organizacao),
        "lideres": lideres,
        "equipes_do_filtro": equipes,
        "status_do_filtro": situacao.para_procurar(organizacao, filtros["status"]),
        "prazos_do_filtro": PRAZOS,
        "manter": manter,
        # chosen before it was deleted, or before the person left: the form says so instead of seeming to have no filter
        "tag_apagada": bool(filtros["tag"]) and not Tag.objects.filter(organizacao=organizacao, pk=_pk(filtros["tag"])).exists(),
        "lider_saiu": escolhido not in ("", EU, SEM) and not da_equipe and not lideres.filter(pk=_pk(escolhido)).exists(),
        "equipe_apagada": da_equipe and escolhido not in [equipe.valor for equipe in equipes],
    }
    if de_todos:
        pagina["fluxos_do_filtro"] = Fluxo.objects.visiveis_para(membro).order_by("arquivado", "nome")
    if organizacao.recursos["filtros_salvos"]:
        atual = consulta(filtros, de_todos)
        pode_configurar = membro.pode("fluxos.configurar")
        salvos = list(FiltroSalvo.objects.filter(organizacao=organizacao, fluxo=fluxo).de(membro))
        for salvo in salvos:
            salvo.em_uso = salvo.consulta == atual
            salvo.pode_apagar = salvo.dono_id is not None or pode_configurar
            salvo.endereco = "?" + "&".join(filter(None, (salvo.consulta, urlencode(manter))))
        em_uso = next((salvo for salvo in salvos if salvo.em_uso), None)
        pagina |= {
            "filtros_salvos": salvos,
            "filtro_em_uso": em_uso,
            "filtro_a_salvar": atual if em_uso is None else "",
            "pode_compartilhar_filtro": pode_configurar,
        }
    return pagina


def salvar(membro, fluxo, nome, pedido, compartilhado=False):
    """Keeps the filters in the query string `pedido` with a name, for the member or, `compartilhado`, for everybody who
    sees the flow (`fluxo` None: the page of all the cards). A name already used there gets the new filters."""
    nome = " ".join(nome.split())[:60]
    if not nome:
        raise ValidationError(_("Dê um nome ao filtro."))
    guardada = consulta(ler(QueryDict(pedido), fluxo is None), fluxo is None)
    if not guardada:
        raise ValidationError(_("Escolha pelo menos um filtro antes de salvar."))
    if len(guardada) > FiltroSalvo._meta.get_field("consulta").max_length:
        raise ValidationError(_("A busca é longa demais para salvar."))
    lugar = {"organizacao": membro.organizacao, "fluxo": fluxo, "dono": None if compartilhado else membro.usuario}
    if existente := FiltroSalvo.objects.filter(nome__iexact=nome, **lugar).first():
        existente.nome, existente.consulta = nome, guardada
        existente.save(update_fields=["nome", "consulta"])
        return existente
    if FiltroSalvo.objects.filter(**lugar).count() >= MAXIMO_POR_LUGAR:
        raise ValidationError(_("Há filtros salvos demais aqui. Apague um que não usa mais."))
    return FiltroSalvo.objects.create(nome=nome, consulta=guardada, **lugar)
