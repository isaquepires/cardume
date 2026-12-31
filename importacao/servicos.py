"""Bringing a file in, step by step: keep it as a draft, create its cards, undo it."""

from datetime import timedelta
from pathlib import PurePath

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from organizacoes import auditoria
from trabalho import servicos as trabalho
from trabalho.models import Tag

from . import leitura, outros, plano
from .models import Importacao

# a line in the timeline of each card, after the name of who imported it
IMPORTOU = gettext_noop("importou o card de %(arquivo)s.")
MB = 1024 * 1024
TAMANHO_MAXIMO = 20 * MB
# a draft holds the whole file: one left behind goes away
VALIDADE_DO_RASCUNHO = timedelta(days=2)
RASCUNHOS_POR_PESSOA = 5


def comecar(envio, membro, *, fluxo=None, nome="", privado=False):
    """Reads the uploaded file and keeps it as a draft, with the choices the plan suggests. Raises
    leitura.ArquivoRecusado. Without a flow, the import creates one, called `nome` or after the file."""
    tabela = leitura.ler(envio.read(), envio.name)
    if fluxo is None:
        nome = nome.strip() or tabela.nome or PurePath(envio.name).stem.replace("_", " ").strip() or _("Cards importados")
    return _guardar(
        envio,
        tabela,
        membro,
        fluxo=fluxo,
        nome_do_fluxo="" if fluxo else nome[:120],
        privado=privado and fluxo is None,
        escolhas=plano.escolhas_iniciais(tabela, fluxo, membro),
    )


def comecar_outro(envio, membro, codigo, importador):
    """The same, for a file with something of the module with this code."""
    tabela = leitura.ler(envio.read(), envio.name)
    return _guardar(envio, tabela, membro, o_que=codigo, escolhas=outros.escolhas_iniciais(tabela, importador, membro))


def _guardar(envio, tabela, membro, **campos):
    nova = Importacao.objects.create(
        organizacao=membro.organizacao,
        criada_por=membro.usuario,
        arquivo=envio.name[-200:],
        origem=tabela.origem,
        tabela=tabela.como_json(),
        **campos,
    )
    rascunhos = Importacao.objects.filter(criada_por=membro.usuario, situacao=Importacao.Situacao.RASCUNHO)
    antigos = list(rascunhos.order_by("-pk").values_list("pk", flat=True)[RASCUNHOS_POR_PESSOA:])
    rascunhos.filter(pk__in=antigos).delete()
    return nova


@transaction.atomic
def importar(importacao, membro):
    """Creates the draft's cards, all or none, and returns the import, now done."""
    importacao = Importacao.objects.select_for_update(of=("self",)).select_related("fluxo").get(pk=importacao.pk)
    if importacao.situacao != Importacao.Situacao.RASCUNHO:
        raise ValidationError(_("Este arquivo já foi importado."))
    if not membro.pode("cards.criar") or (importacao.fluxo is None and not membro.pode("fluxos.criar")):
        raise PermissionDenied
    feito = plano.planejar(importacao, membro)
    if feito.impedimentos:
        raise ValidationError(feito.impedimentos)
    organizacao, autor = membro.organizacao, membro.usuario

    fluxo = importacao.fluxo
    if fluxo is None:
        fluxo = trabalho.criar_fluxo(
            organizacao,
            importacao.nome_do_fluxo,
            autor,
            colunas=[{"nome": coluna["nome"], "tipo": coluna["tipo"]} for coluna in feito.colunas],
            privado=importacao.privado,
        )
        colunas = {
            coluna["chave"]: criada for coluna, criada in zip(feito.colunas, fluxo.colunas.order_by("ordem"), strict=True)
        }
    else:
        colunas = {str(coluna.pk): coluna for coluna in fluxo.colunas.all()}
    for nome in feito.tags_novas:
        trabalho.criar_tag(organizacao, nome)
    tags = {tag.nome: tag for tag in Tag.objects.filter(organizacao=organizacao)}

    cards = trabalho.criar_cards_em_lote(
        organizacao,
        [
            trabalho.CardNovo(
                titulo=linha.titulo,
                descricao=linha.descricao,
                coluna=colunas[linha.coluna],
                status=linha.status,
                prazo=linha.prazo,
                lider=linha.lider,
                equipe=linha.equipe,
                tags=[tags[nome] for nome in linha.tags],
                tarefas=linha.tarefas,
                comentarios=linha.comentarios,
            )
            for linha in feito.linhas
        ],
        autor,
        IMPORTOU,
        arquivo=importacao.arquivo,
    )
    for i, destino in feito.destinos.items():
        valores = {card: linha.modulos[i] for card, linha in zip(cards, feito.linhas, strict=True) if i in linha.modulos}
        if destino.gravar and valores:
            destino.gravar(fluxo, feito.colunas_do_arquivo[i].nome, valores, feito.leitor, autor)

    importacao.cards.add(*cards)
    importacao.fluxo = fluxo
    importacao.situacao = Importacao.Situacao.FEITA
    importacao.total = len(cards)
    importacao.tabelas = sorted(trabalho.tabelas_com_cards([card.pk for card in cards]))
    importacao.tabela, importacao.escolhas = None, {}
    importacao.feita_em = timezone.now()
    importacao.save()
    auditoria.registrar(
        organizacao, "importacao_feita", autor, arquivo=importacao.arquivo, fluxo=fluxo.nome, cards=len(cards)
    )
    return importacao


def o_que_desfaz(importacao):
    """How many of the import's cards undoing it deletes, and how many stay because someone has used them."""
    cards = importacao.cards.all()
    apagar = len(trabalho.cards_sem_uso(cards, importacao.feita_em, importacao.tabelas))
    return apagar, cards.count() - apagar


@transaction.atomic
def desfazer(importacao, por):
    """Deletes the cards the import created and nobody has used since. The flow, the tags and the fields it created
    stay. Returns how many cards went and the ones that stay."""
    importacao = Importacao.objects.select_for_update().get(pk=importacao.pk)
    if importacao.situacao != Importacao.Situacao.FEITA:
        raise ValidationError(_("Esta importação já foi desfeita."))
    apagados, ficam = trabalho.desfazer_lote(importacao.cards.all(), importacao.feita_em, importacao.tabelas)
    importacao.situacao = Importacao.Situacao.DESFEITA
    importacao.desfeita_em = timezone.now()
    importacao.save(update_fields=["situacao", "desfeita_em"])
    auditoria.registrar(
        importacao.organizacao, "importacao_desfeita", por, arquivo=importacao.arquivo, cards=apagados
    )
    return apagados, ficam


def limpar_rascunhos():
    """The worker's round: deletes the drafts nobody went on with."""
    Importacao.objects.filter(
        situacao=Importacao.Situacao.RASCUNHO, criada_em__lt=timezone.now() - VALIDADE_DO_RASCUNHO
    ).delete()


def dados_pessoais(usuario, organizacoes):
    """The files the person brought, for the export of their data."""
    importacoes = Importacao.objects.filter(criada_por=usuario, organizacao__in=organizacoes).select_related("organizacao")
    return [
        {
            "organizacao": importacao.organizacao.slug,
            "arquivo": importacao.arquivo,
            "criada_em": importacao.criada_em,
            "situacao": importacao.situacao,
            "o_que": importacao.o_que or "cards",
            "quantos": importacao.total,
        }
        for importacao in importacoes
    ]
