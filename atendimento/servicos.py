"""The service inbox. The worker reads the installation's mailbox over IMAP; each email goes to the organization whose
key follows the "+" in the address it was sent to. A reply (its In-Reply-To or References name an email of a card)
joins that card's conversation; a new conversation becomes a card in the inbox's column, with the sender as a
contact, found by their email or created. Automatic emails (out-of-office replies, bounces, lists) are left out, so
two robots cannot keep answering each other."""

import email
import imaplib
import logging
import re
import time
from datetime import timedelta
from email import policy
from email.utils import getaddresses, parseaddr
from html import unescape

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from contatos import servicos as contatos
from contatos.models import Contato, Mensagem
from modulos.registro import ligado
from organizacoes import auditoria
from organizacoes.models import Membro
from trabalho import servicos as trabalho
from trabalho import sinais

from .models import Caixa

logger = logging.getLogger("cardume.atendimento")

RECEBEU = gettext_noop("recebeu um e-mail dos contatos: “%(assunto)s”.")
SEM_ASSUNTO = gettext_noop("(sem assunto)")
# emails an organization's inbox takes in an hour; past it, the rest waits in the mailbox for the next hour
LIMITE_POR_HORA = 200
# emails read from the mailbox in each round of the worker
POR_RODADA = 50
TAMANHO_DO_TEXTO = 20000
# seconds between two readings of the mailbox: the worker runs every 30 seconds, and mail servers limit logins
INTERVALO = 120
_proxima_leitura = 0.0
# the line a mail app writes above the quoted message in a reply ("On Mon, ... Ana wrote:")
CITACAO = re.compile(r"^(On|Em|Le|El|Am) .*(wrote|escreveu|a écrit|escribió|schrieb):\s*$")
# the headers that may carry the address the email was sent to (forwarding services put it in the last ones)
CABECALHOS_DE_DESTINO = ("To", "Cc", "Delivered-To", "X-Original-To", "X-Forwarded-To", "Envelope-To")


def configurada():
    """Whether the installation has a mailbox for the inbox."""
    return all(
        (settings.CAIXA_ENDERECO, settings.CAIXA_IMAP_SERVIDOR, settings.CAIXA_IMAP_USUARIO, settings.CAIXA_IMAP_SENHA)
    )


def caixa_de(organizacao):
    return Caixa.objects.get_or_create(organizacao=organizacao)[0]


def endereco(caixa):
    """The inbox's address: the installation's mailbox with the organization's key after a "+"."""
    local, _arroba, dominio = settings.CAIXA_ENDERECO.partition("@")
    return f"{local}+{caixa.chave}@{dominio}"


def configurar(caixa, coluna, lider, ativa, *, por=None):
    if coluna is not None and coluna.fluxo.organizacao_id != caixa.organizacao_id:
        raise ValueError("column of another organization")
    caixa.coluna, caixa.lider, caixa.ativa = coluna, lider, ativa
    caixa.save()
    auditoria.registrar(caixa.organizacao, "caixa_configurada", por)


def endereco_de_resposta(sender, card, por, **kwargs):
    """Receiver of contatos.sinais.endereco_de_resposta: with the inbox on and working, replies to a card's emails
    come back to the inbox, and so to the card."""
    organizacao = card.organizacao
    if not configurada() or not ligado(organizacao, "atendimento"):
        return None
    caixa = Caixa.objects.filter(organizacao=organizacao, ativa=True).first()
    return endereco(caixa) if caixa is not None else None


# Flow templates: the flow that receives the inbox's emails keeps it


def exportar_fluxo(fluxo):
    caixa = Caixa.objects.filter(organizacao=fluxo.organizacao, coluna__fluxo=fluxo).select_related("coluna").first()
    if caixa is None:
        return None
    return {"coluna": list(fluxo.colunas.order_by("ordem").values_list("pk", flat=True)).index(caixa.coluna_id)}


def importar_fluxo(fluxo, dados, por):
    """A flow made from a template that received the inbox's emails receives them, if the inbox has no column yet."""
    caixa = caixa_de(fluxo.organizacao)
    colunas = list(fluxo.colunas.order_by("ordem"))
    indice = dados.get("coluna") if isinstance(dados, dict) else None
    if caixa.coluna_id is None and isinstance(indice, int) and 0 <= indice < len(colunas):
        caixa.coluna = colunas[indice]
        caixa.save(update_fields=["coluna"])


# Receiving


def _caixa_do_destino(mensagem):
    local, _arroba, dominio = settings.CAIXA_ENDERECO.lower().partition("@")
    padrao = re.compile(rf"^{re.escape(local)}\+([a-z0-9]+)@{re.escape(dominio)}$")
    enderecos = getaddresses([str(valor) for cabecalho in CABECALHOS_DE_DESTINO for valor in mensagem.get_all(cabecalho, [])])
    for _nome, endereco_ in enderecos:
        achado = padrao.match(endereco_.strip().lower())
        if achado:
            caixa = Caixa.objects.filter(chave=achado.group(1)).select_related("organizacao", "coluna__fluxo").first()
            if caixa is not None:
                return caixa
    return None


def _automatico(mensagem, remetente):
    auto = str(mensagem.get("Auto-Submitted", "no")).strip().lower()
    precedencia = str(mensagem.get("Precedence", "")).strip().lower()
    local = remetente.partition("@")[0].lower()
    return (
        auto != "no"
        or precedencia in {"bulk", "junk", "list", "auto_reply"}
        or mensagem.get("List-Id") is not None
        or mensagem.get("X-Autoreply") is not None
        or mensagem.get("X-Autorespond") is not None
        or local in {"mailer-daemon", "postmaster", "noreply", "no-reply", "nao-responda"}
    )


def _texto(mensagem):
    """The email's text: its plain part, or its HTML part without the tags."""
    parte = mensagem.get_body(preferencelist=("plain", "html"))
    if parte is None:
        return ""
    try:
        conteudo = parte.get_content()
    except (LookupError, UnicodeError):
        conteudo = (parte.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
    if parte.get_content_subtype() == "html":
        conteudo = unescape(strip_tags(re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", conteudo)))
    linhas = [linha.rstrip() for linha in conteudo.replace("\r\n", "\n").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()[:TAMANHO_DO_TEXTO]


def _sem_citacao(texto):
    """A reply's text without the message it quotes: from the "On ... wrote:" line on (it may take two lines), and the
    "> " lines at the end. The whole text when nothing would be left."""
    linhas = texto.split("\n")
    for indice, linha in enumerate(linhas):
        if CITACAO.match(linha.strip()):
            linhas = linhas[:indice]
            break
        if indice and CITACAO.match(f"{linhas[indice - 1]} {linha}".strip()):
            linhas = linhas[: indice - 1]
            break
    while linhas and (linhas[-1].startswith(">") or not linhas[-1].strip()):
        linhas.pop()
    resposta = "\n".join(linhas).strip()
    return resposta or texto


def _ids(valor):
    return re.findall(r"<[^<>\s]+>", str(valor or ""))


def receber(bruto):
    """Takes in one email (its raw bytes). Returns what became of it: "novo" (a new card), "resposta" (it joined a
    card), or why it was left out: "sem_caixa", "desligado", "automatico", "sem_remetente", "repetido", "limite" and
    "sem_coluna" (these two stay in the mailbox, for later)."""
    mensagem = email.message_from_bytes(bruto, policy=policy.default)
    caixa = _caixa_do_destino(mensagem)
    if caixa is None or not caixa.ativa:
        return "sem_caixa"
    organizacao = caixa.organizacao
    if not ligado(organizacao, "atendimento"):
        return "desligado"
    nome, remetente = parseaddr(str(mensagem.get("From", "")))
    remetente = remetente.strip().lower()
    if "@" not in remetente:
        return "sem_remetente"
    if _automatico(mensagem, remetente):
        return "automatico"
    message_id = str(mensagem.get("Message-ID", "")).strip()[:250]
    if message_id and Mensagem.objects.filter(organizacao=organizacao, message_id=message_id).exists():
        return "repetido"
    uma_hora = timezone.now() - timedelta(hours=1)
    recebidas = Mensagem.objects.filter(
        organizacao=organizacao, direcao=Mensagem.Direcao.RECEBIDA, enviada_em__gte=uma_hora
    )
    if recebidas.count() >= LIMITE_POR_HORA:
        return "limite"

    referencias = _ids(mensagem.get("In-Reply-To")) + _ids(mensagem.get("References"))
    anterior = (
        Mensagem.objects.filter(organizacao=organizacao, message_id__in=referencias).select_related("card").last()
        if referencias
        else None
    )
    if anterior is None and caixa.coluna is None:
        return "sem_coluna"
    assunto = " ".join(str(mensagem.get("Subject", "")).split())[:200] or _(SEM_ASSUNTO)
    corpo = _texto(mensagem)
    corpo = (_sem_citacao(corpo) if anterior is not None else corpo) or "—"
    with transaction.atomic():
        if anterior is not None:
            card, resultado = anterior.card, "resposta"
        else:
            card = trabalho.criar_card(organizacao, assunto, None, coluna=caixa.coluna, descricao=corpo)
            # a lead who has left the organization is skipped, rather than losing the email
            if caixa.lider_id and Membro.objects.filter(organizacao=organizacao, usuario_id=caixa.lider_id).exists():
                trabalho.editar_card(card, None, lider=caixa.lider)
            resultado = "novo"
        contato = Contato.objects.filter(organizacao=organizacao, email__iexact=remetente).order_by("pk").first()
        if contato is None:
            contato = contatos.criar_contato(organizacao, {"nome": (nome or remetente)[:120], "email": remetente})
        contatos.vincular(card, contato, None)
        recebida = Mensagem.objects.create(
            organizacao=organizacao,
            card=card,
            direcao=Mensagem.Direcao.RECEBIDA,
            assunto=assunto,
            corpo=corpo,
            message_id=message_id,
        )
        recebida.contatos.set([contato])
        trabalho.registrar_no_card(card, None, RECEBEU, assunto=assunto)
        transaction.on_commit(lambda: _avisar(card, recebida, contato))
    return resultado


def _avisar(card, recebida, contato):
    """Tells the card's people that an email arrived (the notifications module, when on)."""
    pessoas = [card.lider, card.criado_por, *card.equipe.all()]
    sinais.aviso.send(
        sender=Mensagem,
        organizacao=card.organizacao,
        destinatarios=[pessoa for pessoa in pessoas if pessoa is not None],
        tipo="atendimento.email",
        card=card,
        caminho=reverse("contatos:emails", args=[card.organizacao.slug, card.numero]) + f"#email-{recebida.pk}",
        permissao="contatos.ver",
        dados={"remetente": contato.nome, "assunto": recebida.assunto},
    )


def buscar_emails():
    """Run by the worker: reads the mailbox's unread emails and takes each one in, marking it read; those that must
    wait (no column yet, the hourly limit) stay unread. Returns how many were taken in."""
    global _proxima_leitura
    if not configurada() or time.monotonic() < _proxima_leitura:
        return 0
    _proxima_leitura = time.monotonic() + INTERVALO
    feitos = 0
    with imaplib.IMAP4_SSL(settings.CAIXA_IMAP_SERVIDOR, settings.CAIXA_IMAP_PORTA, timeout=30) as imap:
        imap.login(settings.CAIXA_IMAP_USUARIO, settings.CAIXA_IMAP_SENHA)
        imap.select("INBOX")
        _tipo, dados = imap.uid("search", None, "UNSEEN")
        for uid in (dados[0] or b"").split()[:POR_RODADA]:
            _tipo, partes = imap.uid("fetch", uid, "(BODY.PEEK[])")
            bruto = next((parte[1] for parte in partes if isinstance(parte, tuple)), None)
            if bruto is None:
                continue
            try:
                resultado = receber(bruto)
            except Exception:
                # marked read all the same, or a broken email would be read again every round; it stays in the
                # mailbox for whoever looks into the log
                logger.exception("[ERROR] could not take in the email with uid %s", uid.decode())
                resultado = "erro"
            if resultado in {"limite", "sem_coluna"}:
                continue
            imap.uid("store", uid, "+FLAGS", "(\\Seen)")
            feitos += resultado in {"novo", "resposta"}
    return feitos
