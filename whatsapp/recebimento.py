"""What Meta tells: messages people sent and what became of ours. It may tell the same thing more than once, late or
out of order, so a message is known by its id and a status never goes back."""

import json
import logging
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.db import InterfaceError, OperationalError, transaction
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from contatos import servicos as contatos
from trabalho import servicos as trabalho
from trabalho import sinais
from trabalho.models import Evento

from . import servicos, telefones
from .models import JANELA, Conta, Conversa, Mensagem

logger = logging.getLogger("cardume.whatsapp")

RECEBEU = gettext_noop("recebeu mensagens no WhatsApp.")
TAMANHO_DO_TEXTO = 20000
# the card's timeline gets a line for the first message of a stretch, not one for each
INTERVALO_DAS_LINHAS = timedelta(hours=1)
# after a card is done, "thank you" still belongs to it; what comes later is another matter
DEPOIS_DE_PRONTO = timedelta(hours=24)

MIDIAS = {
    "image": Mensagem.Tipo.IMAGEM,
    "video": Mensagem.Tipo.VIDEO,
    "audio": Mensagem.Tipo.AUDIO,
    "document": Mensagem.Tipo.DOCUMENTO,
    "sticker": Mensagem.Tipo.FIGURINHA,
}
SITUACOES = {
    "sent": Mensagem.Situacao.ENVIADA,
    "delivered": Mensagem.Situacao.ENTREGUE,
    "read": Mensagem.Situacao.LIDA,
    "played": Mensagem.Situacao.LIDA,
    "failed": Mensagem.Situacao.FALHOU,
}
# what each situation may still become
DEPOIS_DE = {
    Mensagem.Situacao.ENVIANDO: {"enviada", "entregue", "lida", "falhou"},
    Mensagem.Situacao.ENVIADA: {"entregue", "lida", "falhou"},
    Mensagem.Situacao.ENTREGUE: {"lida"},
    Mensagem.Situacao.FALHOU: {"entregue", "lida"},
}


class TenteDepois(Exception):
    """Meta told about a message still being sent here: it should tell again in a while."""


def receber(conta, dados):
    """Takes in what Meta sent. Each thing on its own, so one that Cardume cannot read does not hold the others."""
    tarde = False
    with translation.override(settings.LANGUAGE_CODE):
        for valor in _valores(conta, dados):
            for mensagem in _lista(valor, "messages"):
                _cuidar(conta, _receber_mensagem, valor, mensagem)
            for status in _lista(valor, "statuses"):
                tarde |= _cuidar(conta, _receber_status, status) == "depois"
    if tarde:
        raise TenteDepois


def _valores(conta, dados):
    """The parts of the payload about messages of this number: an app may serve several."""
    for entrada in _lista(dados, "entry"):
        for mudanca in _lista(entrada, "changes"):
            valor = mudanca.get("value")
            if mudanca.get("field") != "messages" or not isinstance(valor, dict):
                continue
            if str((valor.get("metadata") or {}).get("phone_number_id")) == conta.numero_id:
                yield valor


def _lista(dados, chave):
    itens = dados.get(chave) if isinstance(dados, dict) else None
    return [item for item in itens if isinstance(item, dict)] if isinstance(itens, list) else []


def _cuidar(conta, funcao, *argumentos):
    try:
        with transaction.atomic():
            # one at a time in each number: two messages of someone new must not become two cards
            conta = Conta.objects.select_for_update(of=("self",)).select_related("organizacao").get(pk=conta.pk)
            return funcao(conta, *argumentos)
    except (OperationalError, InterfaceError):
        raise  # the database is out: Meta gets an error and tells again
    except Exception:
        # not the content, which is somebody's conversation
        logger.exception("[ERROR] could not take in something from WhatsApp for the organization %s", conta.organizacao_id)
        return None


def _texto(valor, tamanho=TAMANHO_DO_TEXTO):
    return str(valor or "").replace("\x00", "").strip()[:tamanho]


def _momento(valor):
    """When it happened, from WhatsApp's clock, never later than now."""
    agora = timezone.now()
    try:
        return min(datetime.fromtimestamp(int(valor), UTC), agora)
    except (TypeError, ValueError, OverflowError, OSError):
        return agora


# Messages


def _ler(mensagem):
    """(type, text, media id, file name) of a message."""
    tipo = mensagem.get("type")
    parte = mensagem.get(tipo) if isinstance(tipo, str) else None
    if tipo == "text":
        return Mensagem.Tipo.TEXTO, _texto(parte["body"]), "", ""
    if tipo in MIDIAS:
        return MIDIAS[tipo], _texto(parte.get("caption")), _texto(parte["id"], 100), _texto(parte.get("filename"), 200)
    if tipo == "button":
        return Mensagem.Tipo.TEXTO, _texto(parte.get("text") or parte.get("payload")), "", ""
    if tipo == "interactive":
        escolha = parte.get(parte.get("type")) or {}
        if escolha.get("title"):
            return Mensagem.Tipo.TEXTO, _texto(escolha["title"]), "", ""
    if tipo == "location":
        latitude, longitude = float(parte["latitude"]), float(parte["longitude"])
        mapa = f"https://www.openstreetmap.org/?mlat={latitude}&mlon={longitude}#map=17/{latitude}/{longitude}"
        linhas = [_texto(parte.get("name"), 300), _texto(parte.get("address"), 500), mapa]
        return Mensagem.Tipo.LOCALIZACAO, "\n".join(linha for linha in linhas if linha), "", ""
    if tipo == "contacts" and isinstance(parte, list):
        linhas = []
        for pessoa in parte:
            nome = _texto((pessoa.get("name") or {}).get("formatted_name"), 200)
            numeros = ", ".join(_texto(fone.get("phone"), 40) for fone in pessoa.get("phones") or [] if fone.get("phone"))
            linhas.append(f"{nome}: {numeros}" if nome and numeros else nome or numeros)
        return Mensagem.Tipo.CONTATO, _texto("\n".join(linha for linha in linhas if linha)), "", ""
    return Mensagem.Tipo.OUTRO, "", "", ""


def _receber_mensagem(conta, valor, dados):
    tipo = dados.get("type")
    if tipo == "system":
        return _mudou_de_numero(conta, dados)
    telefone = telefones.so_digitos(dados.get("from"))[:20]
    usuario_id = _texto(dados.get("from_user_id"), 160)
    wamid = _texto(dados.get("id"), 250)
    if not wamid or not (telefone or usuario_id):
        return None
    if tipo == "reaction":
        return _reagiu(conta, telefone, usuario_id, dados["reaction"])
    if Mensagem.objects.filter(organizacao=conta.organizacao, wamid=wamid).exists():
        return None
    tipo, texto, midia_id, midia_nome = _ler(dados)
    conversa = _conversa(conta, telefone, usuario_id, _nome(valor, telefone, usuario_id))
    quando = _momento(dados.get("timestamp"))
    citada = _citada(conta, conversa, dados)
    card, novo = _card(conta, conversa, citada, texto)
    recebida = Mensagem.objects.create(
        organizacao=conta.organizacao,
        card=card,
        conversa=conversa,
        contato=conversa.contato,
        direcao=Mensagem.Direcao.RECEBIDA,
        tipo=tipo,
        texto=texto,
        enviada_em=quando,
        wamid=wamid,
        resposta_a=citada,
        midia_id=midia_id,
        midia_nome=midia_nome,
        midia_situacao=Mensagem.Midia.PENDENTE if midia_id else "",
        midia_tentar_em=timezone.now() if midia_id else None,
    )
    # someone writing a lot at once is one notice, not twenty
    nova_vez = novo or not conversa.esperando_resposta or conversa.ultima_em is None or quando - conversa.ultima_em > INTERVALO_DAS_LINHAS
    conversa.card = card
    conversa.janela_ate = max(filter(None, (conversa.janela_ate, quando + JANELA)))
    conversa.ultima_em = max(filter(None, (conversa.ultima_em, quando)))
    conversa.esperando_resposta = True
    conversa.save()
    if card is not None:
        escrever_na_linha_do_tempo(card, None, RECEBEU)
        if nova_vez:
            transaction.on_commit(lambda: _avisar(card, recebida))
    return recebida


def _nome(valor, telefone, usuario_id):
    """The name the person uses on WhatsApp."""
    for pessoa in _lista(valor, "contacts"):
        mesma = (usuario_id and pessoa.get("user_id") == usuario_id) or (
            telefone and telefones.so_digitos(pessoa.get("wa_id")) == telefone
        )
        if mesma:
            perfil = pessoa.get("profile") or {}
            return " ".join(_texto(perfil.get("name") or perfil.get("username"), 120).split())
    return ""


def achar_conversa(conta, telefone, usuario_id):
    """The conversation with the person: by their id, or by the number, in any of its spellings."""
    conversa = conta.conversas.filter(usuario_id=usuario_id).first() if usuario_id else None
    if conversa is None and telefone:
        conversa = conta.conversas.filter(telefone__in=telefones.grafias(telefone)).first()
        if conversa is not None and usuario_id and conversa.usuario_id:
            # the number now belongs to someone else
            conversa.telefone = ""
            conversa.save(update_fields=["telefone"])
            conversa = None
    return conversa


def completar_conversa(conversa, telefone, usuario_id):
    """Keeps what WhatsApp now tells about the person: their id, or the number as it writes it."""
    outras = Conversa.objects.filter(conta=conversa.conta_id).exclude(pk=conversa.pk)
    if usuario_id and conversa.usuario_id != usuario_id and not outras.filter(usuario_id=usuario_id).exists():
        conversa.usuario_id = usuario_id
    if telefone and conversa.telefone != telefone and not outras.filter(telefone=telefone).exists():
        conversa.telefone = telefone


def _conversa(conta, telefone, usuario_id, nome):
    conversa = achar_conversa(conta, telefone, usuario_id)
    if conversa is not None:
        completar_conversa(conversa, telefone, usuario_id)
        return conversa
    contato = servicos.contato_do_telefone(conta, telefone)
    if contato is None:
        legivel = telefones.legivel(telefone) if telefone else ""
        contato = contatos.criar_contato(
            conta.organizacao, {"nome": nome or legivel or _("Alguém no WhatsApp"), "telefone": legivel}
        )
    return Conversa.objects.create(conta=conta, contato=contato, telefone=telefone, usuario_id=usuario_id)


def _citada(conta, conversa, dados):
    """The message this one answers, when the person quoted one of the conversation."""
    wamid = _texto((dados.get("context") or {}).get("id"), 250)
    if not wamid:
        return None
    return Mensagem.objects.filter(organizacao=conta.organizacao, conversa=conversa, wamid=wamid).select_related("card").first()


def _card(conta, conversa, citada, texto):
    """(card, whether it is new) for a message: the card of the message it quotes, the one where the conversation is
    happening, or a new one. (None, False) while the organization has not said where new cards go."""
    if citada is not None and citada.card is not None:
        return citada.card, False
    atual = conversa.card
    if atual is not None:
        recente = conversa.ultima_em is not None and conversa.ultima_em > timezone.now() - DEPOIS_DE_PRONTO
        if atual.status == atual.Status.ATIVO or recente:
            return atual, False
    coluna, lider = servicos.destino(conta)
    if coluna is None:
        return None, False
    return _novo_card(conta, conversa, coluna, lider, texto), True


def _novo_card(conta, conversa, coluna, lider, texto):
    titulo = _("WhatsApp de %(nome)s") % {"nome": conversa.contato.nome}
    card = trabalho.criar_card(conta.organizacao, titulo, None, coluna=coluna, descricao=texto)
    if lider is not None:
        trabalho.editar_card(card, None, lider=lider)
    contatos.vincular(card, conversa.contato, None)
    return card


def criar_cards_que_esperam(conta):
    """Turns into cards the conversations that came before the organization chose a column. Returns how many."""
    esperando = Mensagem.objects.filter(conversa__conta=conta, card=None)
    if not esperando.exists() or servicos.destino(conta)[0] is None:
        return 0
    feitos = 0
    with transaction.atomic():
        conta = Conta.objects.select_for_update(of=("self",)).select_related("organizacao").get(pk=conta.pk)
        coluna, lider = servicos.destino(conta)
        for conversa in conta.conversas.filter(mensagens__card=None).distinct().select_related("contato", "card"):
            mensagens = list(conversa.mensagens.filter(card=None))
            card = conversa.card
            if card is None:
                card = _novo_card(conta, conversa, coluna, lider, next((item.texto for item in mensagens if item.texto), ""))
                conversa.card = card
                conversa.save(update_fields=["card"])
            Mensagem.objects.filter(pk__in=[item.pk for item in mensagens]).update(card=card)
            escrever_na_linha_do_tempo(card, None, RECEBEU)
            ultima = mensagens[-1]
            ultima.card = card
            transaction.on_commit(lambda card=card, ultima=ultima: _avisar(card, ultima))
            feitos += 1
    return feitos


def escrever_na_linha_do_tempo(card, autor, frase):
    """A line for the first message of a stretch in each direction; the conversation has its own page."""
    ha_pouco = Evento.objects.filter(
        card=card, tipo=Evento.Tipo.MODULO, autor=autor, dados__frase=frase, quando__gt=timezone.now() - INTERVALO_DAS_LINHAS
    )
    if not ha_pouco.exists():
        trabalho.registrar_no_card(card, autor, frase)


def _avisar(card, recebida):
    """Tells the card's people that someone wrote (the notifications module, when on)."""
    pessoas = [card.lider, card.criado_por, *card.equipe.all()]
    sinais.aviso.send(
        sender=Mensagem,
        organizacao=card.organizacao,
        destinatarios=[pessoa for pessoa in pessoas if pessoa is not None],
        tipo="whatsapp.mensagem",
        card=card,
        caminho=reverse("whatsapp:conversa", args=[card.organizacao.slug, card.numero]) + f"#mensagem-{recebida.pk}",
        dados={"remetente": recebida.contato.nome},
    )


def _reagiu(conta, telefone, usuario_id, reacao):
    """An emoji on one of our messages; without an emoji, the person took it back."""
    conversa = achar_conversa(conta, telefone, usuario_id)
    if conversa is not None:
        Mensagem.objects.filter(
            conversa=conversa, direcao=Mensagem.Direcao.ENVIADA, wamid=_texto(reacao.get("message_id"), 250) or "-"
        ).update(reacao=_texto(reacao.get("emoji"), 40))


def _mudou_de_numero(conta, dados):
    """The person moved to another number, which also changes their id: the conversation follows them, and so does the
    contact, when the phone the team had was the old one."""
    sistema = dados.get("system") or {}
    if sistema.get("type") not in {"user_changed_number", "user_changed_user_id"}:
        return
    antigo, novo = telefones.so_digitos(dados.get("from"))[:20], telefones.so_digitos(sistema.get("wa_id"))[:20]
    antigo_id = _texto(sistema.get("previous_user_id"), 160)
    conversa = conta.conversas.filter(usuario_id=antigo_id).first() if antigo_id else None
    conversa = conversa or achar_conversa(conta, antigo, "")
    if conversa is None:
        return
    antigo = conversa.telefone or antigo
    completar_conversa(conversa, novo, _texto(sistema.get("user_id"), 160))
    conversa.save()
    contato = conversa.contato
    if novo and telefones.completo(contato.telefone, conta.pais) in telefones.grafias(antigo):
        contato.telefone = telefones.legivel(novo)
        contato.save(update_fields=["telefone", "atualizado_em"])


# Statuses


def _receber_status(conta, dados):
    """What became of a message of ours."""
    situacao = SITUACOES.get(dados.get("status"))
    wamid = _texto(dados.get("id"), 250)
    if situacao is None or not wamid:
        return None
    mensagem = (
        Mensagem.objects.filter(organizacao=conta.organizacao, wamid=wamid, direcao=Mensagem.Direcao.ENVIADA)
        .select_related("conversa", "enviada_por", "card", "contato")
        .first()
    )
    if mensagem is None:
        # Meta may be faster than its own answer to whoever is sending. A message sent by another system on the same
        # number is never found, and is let go
        enviando = Mensagem.objects.filter(
            conversa__conta=conta, situacao=Mensagem.Situacao.ENVIANDO, enviada_em__gt=timezone.now() - timedelta(minutes=1)
        )
        return "depois" if enviando.exists() else None
    if mensagem.conversa is not None:
        completar_conversa(
            mensagem.conversa,
            telefones.so_digitos(dados.get("recipient_id"))[:20],
            _texto(dados.get("recipient_user_id"), 160),
        )
        mensagem.conversa.save(update_fields=["telefone", "usuario_id"])
    if situacao not in DEPOIS_DE.get(mensagem.situacao, ()):
        return None
    mensagem.situacao = situacao
    mensagem.erro_codigo, mensagem.erro = None, ""
    if situacao == Mensagem.Situacao.FALHOU:
        problema = next(iter(_lista(dados, "errors")), {})
        mensagem.erro_codigo = int(problema.get("code") or 0) or 131000
        mensagem.erro = _texto((problema.get("error_data") or {}).get("details") or problema.get("title"), 200)
        transaction.on_commit(lambda: _avisar_da_falha(mensagem))
    mensagem.save(update_fields=["situacao", "erro_codigo", "erro"])
    return None


def _avisar_da_falha(mensagem):
    if mensagem.enviada_por is None or mensagem.card is None:
        return
    sinais.aviso.send(
        sender=Mensagem,
        organizacao=mensagem.card.organizacao,
        destinatarios=[mensagem.enviada_por],
        tipo="whatsapp.falha",
        card=mensagem.card,
        caminho=reverse("whatsapp:conversa", args=[mensagem.card.organizacao.slug, mensagem.card.numero])
        + f"#mensagem-{mensagem.pk}",
        dados={
            "contato": mensagem.contato.nome if mensagem.contato else "",
            "codigo": mensagem.erro_codigo,
            "detalhe": mensagem.erro,
        },
    )


def ler_corpo(corpo):
    """The payload as a dict; anything else is empty."""
    try:
        dados = json.loads(corpo)
    except (ValueError, RecursionError):
        return {}
    return dados if isinstance(dados, dict) else {}
