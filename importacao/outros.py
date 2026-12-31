"""Bringing in what belongs to other modules (`modulos.importacao.Importador`), such as contacts: the same draft, check
page and undoing as the cards', with the module saying what each row becomes."""

from dataclasses import dataclass, field

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from modulos.importacao import Previa, ordem_das_datas, tem_barras
from modulos.registro import importadores
from organizacoes import auditoria

from . import plano as planos
from .leitura import ArquivoRecusado, Tabela
from .models import Importacao


@dataclass
class Arquivo:
    """The file as the importer sees it."""

    cabecalho: list
    linhas: list
    numeros: list
    destinos: dict
    leitor: object


@dataclass
class PlanoDeOutro(planos.PlanoDeColunas):
    opcoes: list = field(default_factory=list)  # (Opcao, the chosen value) pairs
    previa: Previa = field(default_factory=Previa)
    quantos: str = ""


def importador(membro, codigo):
    """The importer of the module with this code, or None if it is off or the member may not create what it brings."""
    return importadores(membro).get(codigo)


def escolhas_iniciais(tabela, importador, membro):
    if tabela.origem != Importacao.Origem.PLANILHA:
        raise ArquivoRecusado(_("Este arquivo é um quadro do Trello, que só tem cards. Mande uma planilha .xlsx ou .csv."))
    destinos, opcoes = importador.sugerir(tabela.cabecalho, tabela.linhas, membro)
    return {
        "destinos": destinos,
        "ordem": ordem_das_datas(valor for linha in tabela.linhas for valor in linha if tem_barras(valor)),
        "opcoes": opcoes,
    }


def ler_escolhas(dados, importacao, importador):
    """The choices on the check page. A place that does not exist is ignored by the plan."""
    atuais = importacao.escolhas
    opcoes = {}
    for opcao in importador.opcoes:
        valor = dados.get(f"opcao-{opcao.codigo}")
        opcoes[opcao.codigo] = valor if valor in dict(opcao.valores) else atuais["opcoes"].get(opcao.codigo)
    return {
        "destinos": [dados.get(f"destino-{i}", atual)[:60] for i, atual in enumerate(atuais["destinos"])],
        "ordem": dados.get("ordem") if dados.get("ordem") in ("dmy", "mdy") else atuais["ordem"],
        "opcoes": opcoes,
    }


def _arquivo(tabela, plano):
    return Arquivo(tabela.cabecalho, tabela.linhas, tabela.numeros, plano.destinos, plano.leitor)


def planejar(importacao, importador, membro):
    """What the draft will create, as the member may carry it out."""
    tabela, escolhas = Tabela(**importacao.tabela), importacao.escolhas
    plano = planos.comecar(PlanoDeOutro, tabela, importador.destinos(membro), escolhas, membro.organizacao)
    plano.opcoes = [(opcao, escolhas["opcoes"].get(opcao.codigo)) for opcao in importador.opcoes]
    if importador.obrigatorio not in {destino.codigo for destino in plano.destinos.values()}:
        plano.impedimentos.append(importador.falta)
    if not plano.impedimentos:
        plano.previa = importador.planejar(_arquivo(tabela, plano), escolhas["opcoes"], membro)
        plano.quantos = importador.contar(plano.previa.total)
        if not plano.previa.total:
            plano.impedimentos.append(_("Nada para importar."))
    return plano


@transaction.atomic
def importar(importacao, importador, membro):
    """Creates what the draft's plan says, all or none, and returns the import, now done."""
    importacao = Importacao.objects.select_for_update().get(pk=importacao.pk)
    if importacao.situacao != Importacao.Situacao.RASCUNHO:
        raise ValidationError(_("Este arquivo já foi importado."))
    if not importador.pode(membro):
        raise PermissionDenied
    plano = planejar(importacao, importador, membro)
    if plano.impedimentos:
        raise ValidationError(plano.impedimentos)
    importacao.criados = importador.gravar(plano.previa, _arquivo(Tabela(**importacao.tabela), plano), membro)
    importacao.total = plano.previa.total
    importacao.situacao = Importacao.Situacao.FEITA
    importacao.tabela, importacao.escolhas = None, {}
    importacao.feita_em = timezone.now()
    importacao.save()
    auditoria.registrar(
        membro.organizacao, importador.feita, membro.usuario, arquivo=importacao.arquivo, n=importacao.total
    )
    return importacao


def o_que_desfaz(importacao, importador):
    """How many of the ones the import created undoing it deletes, and how many stay."""
    apagar = importador.sem_uso(importacao.organizacao, importacao.criados, importacao.feita_em)
    return len(apagar), len(importacao.criados) - len(apagar)


@transaction.atomic
def desfazer(importacao, importador, por):
    """Deletes what the import created and nobody has changed or used since. Returns how many went and how many stay."""
    importacao = Importacao.objects.select_for_update().get(pk=importacao.pk)
    if importacao.situacao != Importacao.Situacao.FEITA:
        raise ValidationError(_("Esta importação já foi desfeita."))
    apagar = importador.sem_uso(importacao.organizacao, importacao.criados, importacao.feita_em)
    importador.apagar(importacao.organizacao, apagar)
    ficam = len(importacao.criados) - len(apagar)
    importacao.situacao = Importacao.Situacao.DESFEITA
    importacao.desfeita_em = timezone.now()
    importacao.save(update_fields=["situacao", "desfeita_em"])
    auditoria.registrar(importacao.organizacao, importador.desfeita, por, arquivo=importacao.arquivo, n=len(apagar))
    return len(apagar), ficam
