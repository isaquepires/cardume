"""Forms: saving them, with a line in the audit log, and turning an answer into a card."""

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from organizacoes import auditoria
from trabalho import servicos as trabalho

from .models import Resposta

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
        formulario.organizacao, titulo[:200], autor, coluna=formulario.coluna, descricao="\n".join(linhas)
    )
    Resposta.objects.create(
        formulario=formulario, card=card, dados=[[pergunta.rotulo, texto] for pergunta, texto in respostas]
    )
    return card
