"""Writing to people from a card: freely while the 24 hours of their last message last, with an approved template
after that. The message is kept before it goes, so what Meta tells about it always finds it."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from . import grafo, prontos, servicos, telefones
from .erros import FORA_DA_JANELA
from .models import Conta, Conversa, Mensagem
from .recebimento import completar_conversa, escrever_na_linha_do_tempo

ENVIOU = gettext_noop("escreveu no WhatsApp.")
INCERTA = gettext_noop("O WhatsApp não respondeu, e a mensagem pode ter saído ou não. Confira com a pessoa antes de mandar de novo.")
TAMANHO_DO_TEXTO = 4096
# how many messages an organization may send in an hour, so an account taken over cannot spam at the company's cost
LIMITE_POR_HORA = 500
# past this, a message still going was cut short (the server restarted...)
PARADA = timedelta(minutes=5)


def enviar_texto(conta, conversa, card, texto, por):
    """Sends a text of the person's own words. Raises ValidationError when it cannot go."""
    texto = texto.replace("\x00", "").replace("\r\n", "\n").strip()
    if not texto:
        raise ValidationError(_("Escreva a mensagem."))
    if len(texto) > TAMANHO_DO_TEXTO:
        raise ValidationError(_("A mensagem passa de %(limite)s caracteres.") % {"limite": TAMANHO_DO_TEXTO})
    if not conversa.aberta:
        raise ValidationError(_("Faz mais de 24 horas que a pessoa escreveu. Agora só dá para mandar um modelo aprovado."))
    return _enviar(conta, conversa, card, por, Mensagem.Tipo.TEXTO, texto, {"type": "text", "text": {"body": texto}})


def enviar_modelo(conta, contato, card, chave, valores, por):
    """Sends an approved template with these values, to someone who may never have written. Raises ValidationError
    when it cannot go."""
    modelo = prontos.obter(conta, chave)
    if modelo is None:
        raise ValidationError(_("Este modelo não está mais na lista. Escolha outro."))
    texto, partes = prontos.preencher(modelo, valores)
    corpo = {"name": modelo["nome"], "language": {"code": modelo["idioma"]}}
    if partes:
        corpo["components"] = partes
    conversa = _conversa_para_modelo(conta, contato)
    return _enviar(conta, conversa, card, por, Mensagem.Tipo.MODELO, texto, {"type": "template", "template": corpo})


def _conversa_para_modelo(conta, contato):
    numero = telefones.completo(contato.telefone, conta.pais)
    with transaction.atomic():
        conta = Conta.objects.select_for_update().get(pk=conta.pk)
        if numero:
            conversa = conta.conversas.filter(telefone__in=telefones.grafias(numero)).first()
            return conversa or Conversa.objects.create(conta=conta, contato=contato, telefone=numero)
        conversa = servicos.conversa_do_contato(conta, contato)
    if conversa is None or not (conversa.telefone or conversa.usuario_id):
        raise ValidationError(_("Este contato não tem um telefone completo, com DDD."))
    return conversa


def _enviar(conta, conversa, card, por, tipo, texto, conteudo):
    organizacao = card.organizacao
    if conta.organizacao_id != organizacao.pk or conversa.conta_id != conta.pk:
        raise ValueError("card of another organization")
    uma_hora = timezone.now() - timedelta(hours=1)
    enviadas = Mensagem.objects.filter(organizacao=organizacao, direcao=Mensagem.Direcao.ENVIADA, enviada_em__gte=uma_hora)
    if enviadas.count() >= LIMITE_POR_HORA:
        raise ValidationError(_("A organização já mandou muitas mensagens na última hora. Tente de novo mais tarde."))
    mensagem = Mensagem.objects.create(
        organizacao=organizacao,
        card=card,
        conversa=conversa,
        contato=conversa.contato,
        direcao=Mensagem.Direcao.ENVIADA,
        tipo=tipo,
        texto=texto,
        enviada_por=por,
        situacao=Mensagem.Situacao.ENVIANDO,
    )
    para = {"to": f"+{conversa.telefone}"} if conversa.telefone else {"recipient": conversa.usuario_id}
    corpo = {"messaging_product": "whatsapp", "recipient_type": "individual", **para, **conteudo}
    try:
        resposta = grafo.pedir(conta, "POST", f"{conta.numero_id}/messages", corpo)
        wamid = str(resposta["messages"][0]["id"])[:250]
    except grafo.Recusa as recusa:
        if recusa.incerta:
            return _incerta(mensagem)
        mensagem.delete()
        if recusa.codigo == FORA_DA_JANELA:
            Conversa.objects.filter(pk=conversa.pk).update(janela_ate=None)
        raise ValidationError(recusa.mensagem) from None
    except (KeyError, IndexError, TypeError):
        return _incerta(mensagem)
    pessoa = next(iter(resposta.get("contacts") or []), None)
    with transaction.atomic():
        # the same lock as what comes in, which also changes the conversation
        Conta.objects.select_for_update().get(pk=conta.pk)
        mensagem.wamid, mensagem.situacao = wamid, Mensagem.Situacao.ENVIADA
        mensagem.save(update_fields=["wamid", "situacao"])
        atual = Conversa.objects.get(pk=conversa.pk)
        if isinstance(pessoa, dict):
            # Meta may write the number another way, and that is how it will come back
            completar_conversa(atual, telefones.so_digitos(str(pessoa.get("wa_id") or ""))[:20], "")
        atual.card = card  # the answers come to this card
        atual.ultima_em = mensagem.enviada_em
        atual.esperando_resposta = False
        atual.save()
        escrever_na_linha_do_tempo(card, por, ENVIOU)
    return mensagem


def _incerta(mensagem):
    mensagem.situacao, mensagem.erro = Mensagem.Situacao.FALHOU, INCERTA
    mensagem.save(update_fields=["situacao", "erro"])
    return mensagem


def encerrar_as_paradas():
    """Messages cut short on their way out: nobody knows whether they went. Returns how many."""
    paradas = Mensagem.objects.filter(situacao=Mensagem.Situacao.ENVIANDO, enviada_em__lt=timezone.now() - PARADA)
    return paradas.update(situacao=Mensagem.Situacao.FALHOU, erro=INCERTA)
