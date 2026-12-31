"""Creating, changing and deleting automations, with a line in the organization's audit log for each."""

import copy

from django.db import transaction

from modulos import registro
from organizacoes import auditoria
from trabalho import servicos as trabalho
from trabalho import status as situacao
from trabalho.models import Card, Tag

from .models import Automacao, HorarioDeTrabalho


def _registrar(regra, acao, por):
    auditoria.registrar(regra.organizacao, acao, por, automacao=regra.nome, fluxo=regra.coluna.fluxo.nome)


def criar_automacao(organizacao, campos, *, por=None):
    regra = Automacao.objects.create(organizacao=organizacao, criada_por=por, **campos)
    _registrar(regra, "automacao_criada", por)
    return regra


def alterar_automacao(regra, campos, *, por=None):
    for campo, valor in campos.items():
        setattr(regra, campo, valor)
    regra.save()
    _registrar(regra, "automacao_alterada", por)
    return regra


def apagar_automacao(regra, *, por=None):
    regra.delete()
    _registrar(regra, "automacao_apagada", por)


def mudar_horario(organizacao, dados, *, por=None):
    """Sets the organization's working hours. Runs already waiting keep the time they were given."""
    HorarioDeTrabalho.objects.update_or_create(organizacao=organizacao, defaults=dados)
    auditoria.registrar(organizacao, "horario_de_trabalho", por)


ACOES_QUE_FAZEM_ALGO = ("mover_para", "status", "adicionar_tag", "remover_tag", "prazo", "sigilo", "tirar_do_fluxo")


def exportar_fluxo(fluxo):
    """The rules on the flow's columns, for flow templates and use kits: columns by their position, tags by their
    name; what points to people or to other flows is left out, since a template does not carry them."""
    colunas = {coluna.pk: indice for indice, coluna in enumerate(fluxo.colunas.order_by("ordem", "pk"))}
    tags = dict(Tag.objects.filter(organizacao_id=fluxo.organizacao_id).values_list("pk", "nome"))
    ligadas = registro.acoes_de_automacao(fluxo)
    regras = []
    for regra in Automacao.objects.filter(coluna__fluxo=fluxo).order_by("coluna__ordem", "criada_em", "pk"):
        condicoes = dict(regra.condicoes)
        for chave in ("com_tag", "sem_tag"):
            if condicoes.get(chave):
                condicoes[chave] = tags.get(condicoes[chave])
        acoes = copy.deepcopy(regra.acoes)
        acoes["mover_para"] = colunas.get(acoes.get("mover_para"))
        acoes["vincular_a"] = None
        acoes["lider"] = None
        acoes.pop("equipe_por", None)
        acoes.pop("equipes_por", None)
        acoes.pop("equipe_tirar", None)
        for chave in ("adicionar_tag", "remover_tag"):
            acoes[chave] = tags.get(acoes.get(chave))
        tarefa = acoes.get("tarefa") or {}
        if tarefa.get("responsavel") not in ("", "lider"):
            tarefa["responsavel"] = ""
        dos_modulos = {
            codigo: ligadas[codigo].exportar(acao, fluxo)
            for codigo, acao in (acoes.pop("modulos", None) or {}).items()
            if codigo in ligadas
        }
        if any(dos_modulos.values()):
            acoes["modulos"] = {codigo: acao for codigo, acao in dos_modulos.items() if acao}
        regras.append(
            {
                "nome": regra.nome,
                "coluna": colunas[regra.coluna_id],
                "gatilho": regra.gatilho,
                "atraso_em_minutos": regra.atraso_em_minutos,
                "contagem": regra.contagem,
                "condicoes": {chave: valor for chave, valor in condicoes.items() if valor},
                "acoes": acoes,
                "ativa": regra.ativa,
            }
        )
    return {"regras": regras} if regras else None


def _prazo(dados):
    """The due date action as a template gives it, or {} when it makes no sense."""
    de, dias = (dados or {}).get("de"), (dados or {}).get("dias")
    if de == "tirar":
        return {"de": de}
    if de in ("hoje", "atual") and type(dias) is int and 0 <= dias <= 3650:
        return {"de": de, "dias": dias}
    return {}


def _tag(organizacao, nome):
    """The organization's tag with this name, created when it has none."""
    return trabalho.criar_tag(organizacao, str(nome).strip()[:40]) if nome and str(nome).strip() else None


@transaction.atomic
def importar_fluxo(fluxo, dados, por=None):
    """Creates in the new flow the rules `exportar_fluxo` gave. Tags are found by name, or created; rules whose
    column does not exist, with an unknown trigger or that end up doing nothing are left out."""
    organizacao = fluxo.organizacao
    colunas = list(fluxo.colunas.order_by("ordem", "pk"))

    def coluna(indice):
        return colunas[indice] if isinstance(indice, int) and 0 <= indice < len(colunas) else None

    for item in dados.get("regras", []):
        de_coluna = coluna(item.get("coluna"))
        if de_coluna is None or item.get("gatilho") not in Automacao.Gatilho.values:
            continue
        status = item.get("condicoes", {}).get("status")
        condicoes = {
            "status": status if status in dict(situacao.PARA_PROCURAR) else "",
            "com_tag": getattr(_tag(organizacao, item.get("condicoes", {}).get("com_tag")), "pk", None),
            "sem_tag": getattr(_tag(organizacao, item.get("condicoes", {}).get("sem_tag")), "pk", None),
            "sem_lider": bool(item.get("condicoes", {}).get("sem_lider")),
            "tarefa": str(item.get("condicoes", {}).get("tarefa") or "").strip()[:200],
        }
        acoes_dadas = item.get("acoes") or {}
        destino = coluna(acoes_dadas.get("mover_para"))
        tarefa = acoes_dadas.get("tarefa") or {}
        acoes = {
            "mover_para": destino.pk if destino else None,
            "vincular_a": None,
            "status": acoes_dadas.get("status") if acoes_dadas.get("status") in Card.Status.values else "",
            "adicionar_tag": getattr(_tag(organizacao, acoes_dadas.get("adicionar_tag")), "pk", None),
            "remover_tag": getattr(_tag(organizacao, acoes_dadas.get("remover_tag")), "pk", None),
            "lider": None,
            "prazo": _prazo(acoes_dadas.get("prazo")),
            "sigilo": acoes_dadas.get("sigilo") if acoes_dadas.get("sigilo") in ("secreto", "aberto") else "",
            "tirar_do_fluxo": acoes_dadas.get("tirar_do_fluxo") is True,
            "tarefa": {
                "titulo": str(tarefa.get("titulo") or "").strip()[:200],
                "responsavel": tarefa.get("responsavel") if tarefa.get("responsavel") == "lider" else "",
                "prazo_em_dias": tarefa.get("prazo_em_dias") if isinstance(tarefa.get("prazo_em_dias"), int) else None,
            },
            "card_filho": {"titulo": str((acoes_dadas.get("card_filho") or {}).get("titulo") or "").strip()[:200]},
        }
        dos_modulos = acoes_dadas.get("modulos") or {}
        importadas = {
            codigo: acao.importar(dos_modulos[codigo], fluxo)
            for codigo, acao in registro.acoes_de_automacao(fluxo).items()
            if isinstance(dos_modulos.get(codigo), dict)
        }
        if any(importadas.values()):
            acoes["modulos"] = {codigo: acao for codigo, acao in importadas.items() if acao}
        faz_algo = acoes.get("modulos") or any(acoes[chave] for chave in ACOES_QUE_FAZEM_ALGO)
        if not (faz_algo or acoes["tarefa"]["titulo"] or acoes["card_filho"]["titulo"]):
            continue
        atraso = item.get("atraso_em_minutos")
        criar_automacao(
            organizacao,
            {
                "nome": str(item.get("nome") or "").strip()[:80] or de_coluna.nome,
                "coluna": de_coluna,
                "gatilho": item["gatilho"],
                "atraso_em_minutos": atraso if isinstance(atraso, int) and atraso >= 0 else 0,
                "contagem": item.get("contagem") if item.get("contagem") in Automacao.Contagem.values else Automacao.Contagem.CORRIDA,
                "condicoes": {chave: valor for chave, valor in condicoes.items() if valor},
                "acoes": acoes,
                "ativa": item.get("ativa", True) is not False,
            },
            por=por,
        )
