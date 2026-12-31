"""Forms: saving them, with a line in the audit log, and turning an answer into a card."""

from datetime import date
from decimal import Decimal, InvalidOperation

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from organizacoes import auditoria
from trabalho import planilhas
from trabalho import servicos as trabalho
from trabalho.models import Card

from .lugares import Lugares
from .models import Formulario, Pergunta, Resposta

# answers a form takes per minute, against floods; above it, the page asks to try again soon
LIMITE_POR_MINUTO = 30
# how much visitors may send through one form in an hour, so nobody fills up the organization's space with it
MEGAS_POR_HORA = 200


@transaction.atomic
def salvar_formulario(form, perguntas, *, por=None):
    novo = form.instance.pk is None
    formulario = form.save()
    perguntas.instance = formulario
    perguntas.save()
    acao = "formulario_criado" if novo else "formulario_alterado"
    auditoria.registrar(formulario.organizacao, acao, por, formulario=formulario.nome, fluxo=formulario.coluna.fluxo.nome)
    return formulario


def apagar_formulario(formulario, *, por=None):
    """Deletes the form and its stored answers; the cards they became stay."""
    formulario.delete()
    auditoria.registrar(formulario.organizacao, "formulario_apagado", por, formulario=formulario.nome)


def pode_receber(formulario):
    """Whether the form may take another answer this minute; counts it if so."""
    chave = f"formularios:{formulario.pk}:{timezone.now():%Y%m%d%H%M}"
    cache.add(chave, 0, timeout=120)
    try:
        return cache.incr(chave) <= LIMITE_POR_MINUTO
    except ValueError:
        return True


def cabem_os_arquivos(formulario, arquivos):
    """Whether visitors may still send this much through the form this hour; counts it if so."""
    total = sum(arquivo.size for arquivo in arquivos)
    chave = f"formularios:{formulario.pk}:arquivos:{timezone.now():%Y%m%d%H}"
    cache.add(chave, 0, timeout=2 * 3600)
    try:
        cabe = cache.incr(chave, total) <= MEGAS_POR_HORA * 1024 * 1024
        if not cabe:
            cache.decr(chave, total)
    except ValueError:
        return True
    return cabe


@transaction.atomic
def receber(formulario, respostas, autor=None, *, lugares=None, valores=None):
    """Turns an answer, [(question, text)], into a card in the form's column (named by the answer to the title
    question, or by the form and the time) and keeps it. `valores` are the answers that also go to a module, for
    `lugares` to give them. Returns the card."""
    titulo = next((texto for pergunta, texto in respostas if pergunta.titulo), "")
    if not titulo.strip():
        titulo = f"{formulario.nome} ({date_format(timezone.localtime(), 'SHORT_DATETIME_FORMAT')})"
    linhas = [_("Resposta ao formulário %(nome)s:") % {"nome": formulario.nome}, ""]
    linhas += [f"{pergunta.rotulo}: {texto}" for pergunta, texto in respostas]
    card = trabalho.criar_card(
        formulario.organizacao, titulo[:200], autor, coluna=formulario.coluna, descricao="\n".join(linhas), a_mao=False
    )
    Resposta.objects.create(
        formulario=formulario, card=card, dados=[[pergunta.rotulo, texto] for pergunta, texto in respostas]
    )
    if valores:
        lugares.guardar(card, valores, autor)
    return card


def tabela_de_respostas(formulario, membro, *, por=None):
    """Every answer kept, the newest first, a column for each question: the form's own, in order, and then the ones
    that changed or went since they were answered. The card is named only to who sees it."""
    perguntas = {pergunta.rotulo: pergunta.tipo for pergunta in formulario.perguntas.all()}
    respostas = list(formulario.respostas.select_related("card"))
    for resposta in respostas:
        for rotulo, _texto in resposta.dados:
            perguntas.setdefault(rotulo, Pergunta.Tipo.TEXTO)
    visiveis = cards_visiveis(respostas, membro)
    tabela = planilhas.Planilha(
        nome=f"{formulario.nome}-{timezone.localdate():%Y-%m-%d}",
        titulo=_("Respostas"),
        cabecalho=[_("Recebida em"), _("Card"), _("Título do card"), *perguntas],
    )
    for resposta in respostas:
        card = resposta.card if resposta.card_id in visiveis else None
        dadas = {}
        for rotulo, texto in resposta.dados:
            # two questions may be called the same
            dadas[rotulo] = f"{dadas[rotulo]}\n{texto}" if rotulo in dadas else texto
        tabela.adicionar(
            [
                resposta.recebida_em,
                card.numero if card else None,
                card.titulo if card else "",
                *(_na_planilha(tipo, dadas.get(rotulo, "")) for rotulo, tipo in perguntas.items()),
            ]
        )
    auditoria.registrar(formulario.organizacao, "respostas_exportadas", por, formulario=formulario.nome)
    return tabela


def cards_visiveis(respostas, membro):
    """The ids of the answers' cards the member sees."""
    cards = {resposta.card_id for resposta in respostas}
    return set(Card.objects.visiveis_para(membro).filter(pk__in=cards).values_list("pk", flat=True))


def _na_planilha(tipo, texto):
    """The answer as a number or a date the spreadsheet can count with, when it is one."""
    try:
        if texto and tipo == Pergunta.Tipo.NUMERO:
            return Decimal(texto)
        if texto and tipo == Pergunta.Tipo.DATA:
            return date.fromisoformat(texto)
    except (InvalidOperation, ValueError):
        pass
    return texto


def exportar_fluxo(fluxo):
    """The forms that create cards in the flow, with their questions, for flow templates and use kits. Their columns
    go as positions; their addresses stay behind, since a new flow's forms get new ones."""
    colunas = {coluna.pk: indice for indice, coluna in enumerate(fluxo.colunas.order_by("ordem", "pk"))}
    lugares = Lugares(fluxo.organizacao, fluxo)
    formularios = [
        {
            "nome": formulario.nome,
            "descricao": formulario.descricao,
            "coluna": colunas[formulario.coluna_id],
            "publico": formulario.publico,
            "agradecimento": formulario.agradecimento,
            "perguntas": [
                {
                    "rotulo": pergunta.rotulo,
                    "tipo": pergunta.tipo,
                    "obrigatoria": pergunta.obrigatoria,
                    "opcoes": pergunta.lista_de_opcoes(),
                    "titulo": pergunta.titulo,
                    "destino": lugares.no_modelo(pergunta.destino),
                }
                for pergunta in formulario.perguntas.all()
            ],
        }
        for formulario in Formulario.objects.filter(coluna__fluxo=fluxo).prefetch_related("perguntas").order_by("pk")
    ]
    return {"formularios": formularios} if formularios else None


@transaction.atomic
def importar_fluxo(fluxo, dados, por=None):
    """Creates in the new flow the forms `exportar_fluxo` gave, open and with new addresses, leaving out those whose
    column the flow lacks and questions of unknown types."""
    colunas = list(fluxo.colunas.order_by("ordem", "pk"))
    lugares = Lugares(fluxo.organizacao, fluxo)
    for item in dados.get("formularios", []):
        indice = item.get("coluna")
        nome = str(item.get("nome") or "").strip()[:120]
        if not nome or not isinstance(indice, int) or not 0 <= indice < len(colunas):
            continue
        formulario = Formulario.objects.create(
            organizacao_id=fluxo.organizacao_id,
            nome=nome,
            descricao=str(item.get("descricao") or "")[:2000],
            coluna=colunas[indice],
            publico=bool(item.get("publico", True)),
            agradecimento=str(item.get("agradecimento") or "")[:300],
        )
        titulo_usado, usados = False, set()
        for ordem, pergunta in enumerate(item.get("perguntas", [])):
            rotulo, tipo = str(pergunta.get("rotulo") or "").strip()[:200], pergunta.get("tipo")
            if not rotulo or tipo not in Pergunta.Tipo.values:
                continue
            titulo = bool(pergunta.get("titulo")) and not titulo_usado
            titulo_usado = titulo_usado or titulo
            destino = lugares.do_modelo(str(pergunta.get("destino") or ""))
            if destino in usados or (destino and tipo not in lugares.destinos[destino].tipos):
                destino = ""
            usados.add(destino)
            opcoes = "\n".join(str(opcao).strip() for opcao in pergunta.get("opcoes", []) if str(opcao).strip())
            Pergunta.objects.create(
                formulario=formulario, rotulo=rotulo, tipo=tipo, obrigatoria=bool(pergunta.get("obrigatoria")),
                opcoes=opcoes, titulo=titulo, destino=destino, ordem=ordem,
            )
        auditoria.registrar(fluxo.organizacao, "formulario_criado", por, formulario=formulario.nome, fluxo=fluxo.nome)

