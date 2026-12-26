"""The organization's number: connecting it, where its conversations become cards, who is who, and what the module
answers to the core (the contact's data, a member's data, the worker's rounds)."""

import logging
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Func, Value
from django.db.models.functions import Right
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from atendimento.models import Caixa
from contatos.models import Contato
from modulos.registro import ligado
from organizacoes import auditoria
from organizacoes.models import Membro

from . import grafo, prontos, telefones
from .erros import explicar
from .models import Conta, Conversa, Mensagem

logger = logging.getLogger("cardume.whatsapp")

# how often the worker brings the templates again, since Meta may pause or approve one at any time
VALIDADE_DOS_MODELOS = timedelta(hours=12)


def conta_de(organizacao):
    return Conta.objects.filter(organizacao=organizacao).select_related("coluna__fluxo", "lider").first()


def endereco_dos_avisos(conta):
    """The address Meta calls when something happens. It is the installation's, not the organization's own domain,
    which may change."""
    return settings.ENDERECO_DO_SITE + reverse("whatsapp-geral:avisos", args=[conta.chave])


# Connecting


def conectar(organizacao, *, numero_id, conta_id, token="", segredo="", por=None):
    """Connects the number, or changes its connection, after trying it: reads the number, asks Meta to tell this app
    what happens in the account and brings the templates. An empty token or secret keeps the one there is. Raises
    ValidationError, and then nothing changes."""
    conta = conta_de(organizacao) or Conta(organizacao=organizacao)
    trocou_de_numero = conta.pk is not None and conta.numero_id != numero_id
    conta.numero_id, conta.conta_id = numero_id, conta_id
    conta.token = token or conta.token
    conta.segredo = segredo or conta.segredo
    if not conta.token or not conta.segredo:
        raise ValidationError(_("Informe o token de acesso e a chave secreta do app."))
    try:
        sobre = grafo.pedir(conta, "GET", numero_id, fields="display_phone_number,verified_name")
        grafo.pedir(conta, "POST", f"{conta_id}/subscribed_apps")
        prontos.atualizar(conta)
    except grafo.Recusa as recusa:
        raise ValidationError(recusa.mensagem) from None
    conta.numero = str(sobre.get("display_phone_number") or "")[:40]
    conta.nome = str(sobre.get("verified_name") or "")[:200]
    conta.conectada_em = timezone.now()
    conta.assinatura_recusada_em = conta.token_recusado_em = None
    with transaction.atomic():
        conta.save()
        if trocou_de_numero:
            # the 24 hours count for the number the person wrote to
            conta.conversas.update(janela_ate=None)
        auditoria.registrar(organizacao, "whatsapp_conectado", por, numero=conta.numero or numero_id)
    return conta


def configurar(conta, *, coluna, lider, pais, por=None):
    """Where the new conversations become cards. Those that were waiting for a column become cards now."""
    from . import recebimento

    if coluna is not None and coluna.fluxo.organizacao_id != conta.organizacao_id:
        raise ValueError("column of another organization")
    conta.coluna, conta.lider, conta.pais = coluna, lider, pais
    conta.save(update_fields=["coluna", "lider", "pais"])
    auditoria.registrar(conta.organizacao, "whatsapp_configurado", por)
    recebimento.criar_cards_que_esperam(conta)


def desconectar(conta, por=None):
    """Forgets the number, its token and who is who. The messages stay on their cards."""
    with transaction.atomic():
        Mensagem.objects.filter(organizacao=conta.organizacao, card=None).delete()
        conta.delete()
        auditoria.registrar(conta.organizacao, "whatsapp_desconectado", por, numero=conta.numero)


def destino(conta):
    """(column, lead) of the cards of new conversations: the number's own or, without them, the service inbox's. The
    column is None when nobody chose one, or its flow was archived."""
    caixa = Caixa.objects.filter(organizacao=conta.organizacao_id).select_related("coluna__fluxo", "lider").first()
    coluna = conta.coluna or (caixa.coluna if caixa is not None else None)
    if coluna is not None and coluna.fluxo.arquivado:
        coluna = None
    lider = conta.lider or (caixa.lider if caixa is not None else None)
    if lider is not None and not Membro.objects.filter(organizacao=conta.organizacao_id, usuario=lider).exists():
        lider = None
    return coluna, lider


# Who is who


def contato_do_telefone(conta, numero):
    """The organization's contact with this number, however the team typed it."""
    if not numero:
        return None
    grafias = telefones.grafias(numero)
    # only the last digits in the query: the rest depends on the country code and the ninth digit
    digitos = Func(F("telefone"), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")
    parecidos = (
        Contato.objects.filter(organizacao=conta.organizacao_id)
        .exclude(telefone="")
        .annotate(final=Right(digitos, 8))
        .filter(final=numero[-8:])
        .order_by("-tipo", "pk")  # people before companies
    )
    return next(
        (contato for contato in parecidos if grafias & telefones.grafias(telefones.completo(contato.telefone, conta.pais))),
        None,
    )


def conversa_do_contato(conta, contato):
    """The conversation with the contact, if there is one; a phone two contacts share has only one conversation."""
    conversa = conta.conversas.filter(contato=contato).first()
    if conversa is None and contato.telefone:
        numero = telefones.completo(contato.telefone, conta.pais)
        conversa = conta.conversas.filter(telefone__in=telefones.grafias(numero)).first() if numero else None
    return conversa


# For the core and the contacts module


def dados_do_contato(sender, contato, **kwargs):
    """Receiver of contatos.sinais.dados_do_contato: what this module keeps about the contact."""
    conversas = [
        {"numero": conversa.telefone, "usuario_do_whatsapp": conversa.usuario_id}
        for conversa in Conversa.objects.filter(contato=contato)
    ]
    mensagens = [
        {
            "direcao": mensagem.direcao,
            "tipo": mensagem.tipo,
            "mensagem": mensagem.texto,
            "reacao": mensagem.reacao,
            "arquivo": mensagem.arquivo.nome if mensagem.arquivo else None,
            "quando": mensagem.enviada_em.isoformat(),
            "card": mensagem.card.numero if mensagem.card else None,
        }
        for mensagem in Mensagem.objects.filter(contato=contato).select_related("card", "arquivo")
    ]
    if not conversas and not mensagens:
        return None
    return {"whatsapp": {"conversas": conversas, "mensagens": mensagens}}


def dados_pessoais(usuario, organizacoes):
    """The messages the person sent to contacts from the cards."""
    mensagens = Mensagem.objects.filter(organizacao_id__in=organizacoes, enviada_por=usuario).select_related(
        "organizacao", "card"
    )
    return [
        {
            "organizacao": mensagem.organizacao.slug,
            "card": mensagem.card.numero if mensagem.card else None,
            "mensagem": mensagem.texto,
            "quando": mensagem.enviada_em.isoformat(),
        }
        for mensagem in mensagens.order_by("organizacao__slug", "enviada_em")
    ]


def valores_da_falha(dados):
    """The values of the "did not arrive" notice, in the language of whoever reads it."""
    return {"contato": dados.get("contato") or _("um contato"), "motivo": explicar(dados.get("codigo"), dados.get("detalhe", ""))}


# The worker


def contas_ligadas():
    for conta in Conta.objects.select_related("organizacao__plano", "coluna__fluxo", "lider"):
        if ligado(conta.organizacao, "whatsapp"):
            yield conta


def rodada():
    """Run by the worker: cards for the messages that waited for a column, the photos and documents people sent, the
    messages left halfway and, now and then, the templates again."""
    from . import envio, midias, recebimento

    feitas = envio.encerrar_as_paradas()
    with translation.override(settings.LANGUAGE_CODE):
        for conta in contas_ligadas():
            feitas += recebimento.criar_cards_que_esperam(conta)
            feitas += midias.baixar_pendentes(conta)
            if conta.modelos_em is None or conta.modelos_em < timezone.now() - VALIDADE_DOS_MODELOS:
                # the moment is kept first, so an account Meta refuses is not asked again every round
                Conta.objects.filter(pk=conta.pk).update(modelos_em=timezone.now())
                try:
                    prontos.atualizar(conta)
                except grafo.Recusa as recusa:
                    logger.warning("[WARN] could not read the WhatsApp templates of %s: %s", conta.organizacao.slug, recusa)
    return feitas
