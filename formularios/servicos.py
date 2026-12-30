"""Forms: saving them, with a line in the audit log, and turning an answer into a card."""

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from organizacoes import auditoria
from trabalho import servicos as trabalho

from .models import Formulario, Pergunta, Resposta

# answers a form takes per minute, against floods; above it, the page asks to try again soon
LIMITE_POR_MINUTO = 30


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


@transaction.atomic
def receber(formulario, respostas, autor=None):
    """Turns an answer, [(question, text)], into a card in the form's column (named by the answer to the title
    question, or by the form and the time) and keeps it. Returns the card."""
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
    return card


def exportar_fluxo(fluxo):
    """The forms that create cards in the flow, with their questions, for flow templates and use kits. Their columns
    go as positions; their addresses stay behind, since a new flow's forms get new ones."""
    colunas = {coluna.pk: indice for indice, coluna in enumerate(fluxo.colunas.order_by("ordem", "pk"))}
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
        titulo_usado = False
        for ordem, pergunta in enumerate(item.get("perguntas", [])):
            rotulo, tipo = str(pergunta.get("rotulo") or "").strip()[:200], pergunta.get("tipo")
            if not rotulo or tipo not in Pergunta.Tipo.values:
                continue
            titulo = bool(pergunta.get("titulo")) and not titulo_usado
            titulo_usado = titulo_usado or titulo
            opcoes = "\n".join(str(opcao).strip() for opcao in pergunta.get("opcoes", []) if str(opcao).strip())
            Pergunta.objects.create(
                formulario=formulario, rotulo=rotulo, tipo=tipo, obrigatoria=bool(pergunta.get("obrigatoria")),
                opcoes=opcoes, titulo=titulo, ordem=ordem,
            )
        auditoria.registrar(fluxo.organizacao, "formulario_criado", por, formulario=formulario.nome, fluxo=fluxo.nome)

