import hashlib
import hmac
import json
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST

from atendimento.models import Caixa
from contatos.models import Contato
from modulos.registro import ligado
from organizacoes.acesso import com_organizacao
from trabalho.models import Card

from . import envio, grafo, prontos, recebimento, servicos, telefones
from .forms import ContaForm, DestinoForm, ModeloForm, TextoForm
from .models import Conta, Mensagem

logger = logging.getLogger("cardume.whatsapp")
DOCUMENTACAO = "https://github.com/isaquepires/cardume/blob/main/docs/WHATSAPP.md"
# Meta sends up to 3 MB at a time
TAMANHO_DOS_AVISOS = 3 * 1024 * 1024
# how often the account's page is told of calls, so a busy number does not write to it for each one
INTERVALO_DOS_SINAIS = timedelta(minutes=1)


# What Meta calls


@csrf_exempt
@require_http_methods(["GET", "POST"])
def avisos(request, chave):
    """The address Meta calls: with GET, to check it is ours when the admin registers it there; with POST, to tell
    what happened. The signature, made with the app's secret, says it is really Meta."""
    conta = get_object_or_404(Conta.objects.select_related("organizacao__plano"), chave=chave)
    if request.method == "GET":
        certo = constant_time_compare(request.GET.get("hub.verify_token", ""), conta.codigo_de_verificacao)
        if request.GET.get("hub.mode") != "subscribe" or not certo:
            return HttpResponse(status=403)
        _anotar(conta, "chamada_em")
        return HttpResponse(request.GET.get("hub.challenge", ""), content_type="text/plain")
    # not request.body, which stops at DATA_UPLOAD_MAX_MEMORY_SIZE
    corpo = request.read(TAMANHO_DOS_AVISOS + 1)
    if len(corpo) > TAMANHO_DOS_AVISOS:
        return HttpResponse(status=413)
    esperada = "sha256=" + hmac.new(conta.segredo.encode(), corpo, hashlib.sha256).hexdigest()
    # compared as bytes: the header may bring anything
    if not hmac.compare_digest(request.headers.get("X-Hub-Signature-256", "").encode(), esperada.encode()):
        _anotar(conta, "assinatura_recusada_em")
        return HttpResponse(status=403)
    _anotar(conta, "chamada_em")
    if ligado(conta.organizacao, "whatsapp"):
        try:
            recebimento.receber(conta, recebimento.ler_corpo(corpo))
        except recebimento.TenteDepois:
            return HttpResponse(status=503)
    return HttpResponse("ok", content_type="text/plain")


def _anotar(conta, campo):
    agora, antes = timezone.now(), getattr(conta, campo)
    if antes is None or antes < agora - INTERVALO_DOS_SINAIS:
        Conta.objects.filter(pk=conta.pk).update(**{campo: agora})


# A card's conversation


def _pessoas(conta, card, escolhida):
    """The card's contacts, and those who wrote in it, with how each one can be reached now."""
    contatos = (
        Contato.objects.filter(organizacao=card.organizacao)
        .filter(Q(cards=card) | Q(mensagens_do_whatsapp__card=card))
        .distinct()
        .order_by("nome", "pk")
    )
    pessoas = []
    for contato in contatos:
        conversa = servicos.conversa_do_contato(conta, contato)
        numero = telefones.completo(contato.telefone, conta.pais) or (conversa.telefone if conversa is not None else "")
        pessoas.append(
            {
                "contato": contato,
                "conversa": conversa,
                "aberta": conversa is not None and conversa.aberta,
                "numero": telefones.legivel(numero) if numero else "",
                "alcancavel": bool(numero or (conversa is not None and conversa.usuario_id)),
            }
        )
    atual = next((pessoa for pessoa in pessoas if str(pessoa["contato"].pk) == escolhida), None)
    if atual is None and pessoas:
        # whoever wrote last, or the first one that can be written to
        com_conversa = [pessoa for pessoa in pessoas if pessoa["conversa"] is not None and pessoa["conversa"].ultima_em]
        atual = max(com_conversa, key=lambda pessoa: pessoa["conversa"].ultima_em, default=None) or next(
            (pessoa for pessoa in pessoas if pessoa["alcancavel"]), pessoas[0]
        )
    return pessoas, atual


def _versao(mensagens):
    """Changes when anything the list shows does."""
    partes = [[item.pk, item.situacao, item.reacao, item.midia_situacao, item.midia_erro] for item in mensagens]
    return hashlib.sha256(json.dumps(partes).encode()).hexdigest()[:16]


@com_organizacao(modulo="whatsapp", permissao="whatsapp.ver")
def conversa(request, organizacao, membro, numero):
    """The card's WhatsApp messages and, for whoever may, a new one. The page asks for the list again every few
    seconds (HTMX), and gets it only when something changed."""
    card = get_object_or_404(Card.objects.visiveis_para(membro), numero=numero)
    conta = servicos.conta_de(organizacao)
    mensagens = list(
        card.mensagens_do_whatsapp.select_related("contato", "enviada_por", "arquivo", "resposta_a").order_by("enviada_em", "pk")
    )
    contexto = {"card": card, "conta": conta, "mensagens": mensagens, "versao": _versao(mensagens)}
    if request.htmx and request.method == "GET":
        if request.GET.get("versao") == contexto["versao"]:
            return HttpResponse(status=204)
        # the page was open on a closed conversation, and the person has just written: now it can be answered freely
        contexto["fechada"] = request.GET.get("fechada") == "1"
        contexto["reabriu"] = contexto["fechada"] and bool(mensagens) and mensagens[-1].direcao == Mensagem.Direcao.RECEBIDA
        return render(request, "whatsapp/_mensagens.html", contexto)

    pode_enviar = conta is not None and membro.pode("whatsapp.enviar")
    if request.method == "POST" and not pode_enviar:
        raise PermissionDenied
    if pode_enviar:
        resposta = _escrever(request, membro, card, conta, contexto)
        if resposta is not None:
            return resposta
    contexto["pode_enviar"] = pode_enviar
    contexto["fechada"] = bool(contexto.get("pessoa")) and not contexto["pessoa"]["aberta"]
    return render(request, "whatsapp/conversa.html", contexto)


def _escrever(request, membro, card, conta, contexto):
    """The part of the page that writes: whom to, and the text or the template. Returns a redirect once it is sent."""
    pessoas, pessoa = _pessoas(conta, card, request.POST.get("para") or request.GET.get("para", ""))
    contexto.update(pessoas=pessoas, pessoa=pessoa, modelos=[(prontos.chave(modelo), modelo) for modelo in conta.modelos])
    if pessoa is None:
        return None
    enviando_modelo = request.method == "POST" and request.POST.get("acao") == "modelo"
    chave = request.POST.get("modelo") if enviando_modelo else request.GET.get("modelo")
    modelo = prontos.obter(conta, chave or "")
    contexto["form"] = TextoForm(request.POST if request.method == "POST" and not enviando_modelo else None)
    if modelo is not None:
        contexto.update(
            modelo=modelo, chave=chave, form_do_modelo=ModeloForm(request.POST if enviando_modelo else None, modelo=modelo)
        )
    contexto["outro_card"] = _outro_card(membro, card, pessoa["conversa"])
    if request.method != "POST":
        return None
    form = contexto.get("form_do_modelo") if enviando_modelo else contexto["form"]
    if form is None or not form.is_valid():
        if form is None:
            messages.error(request, _("Este modelo não está mais na lista. Escolha outro."))
        return None
    try:
        if enviando_modelo:
            enviada = envio.enviar_modelo(conta, pessoa["contato"], card, chave, form.valores, request.user)
        elif pessoa["conversa"] is None:
            raise ValidationError(_("Esta pessoa ainda não escreveu. Comece por um modelo aprovado."))
        else:
            enviada = envio.enviar_texto(conta, pessoa["conversa"], card, form.cleaned_data["texto"], request.user)
    except ValidationError as erro:
        form.add_error(None, erro)
        # the window may have closed in the meantime, and the page changes with it
        contexto["pessoas"], contexto["pessoa"] = _pessoas(conta, card, str(pessoa["contato"].pk))
        return None
    if enviada.situacao == Mensagem.Situacao.FALHOU:
        messages.warning(request, enviada.motivo)
    destino = redirect("whatsapp:conversa", slug=card.organizacao.slug, numero=card.numero)
    destino["Location"] += f"?para={pessoa['contato'].pk}#mensagem-{enviada.pk}"
    return destino


def _outro_card(membro, card, conversa_):
    """Where the conversation is happening, when it is not here: writing from this card brings the answers to it. The
    card, or True when the person cannot see which one it is."""
    outro = conversa_.card if conversa_ is not None else None
    if outro is None or outro.pk == card.pk:
        return None
    return outro if Card.objects.visiveis_para(membro).filter(pk=outro.pk).exists() else True


# Settings, for admins


def _pagina(request, organizacao, conta, *, form_da_conta=None, form_do_destino=None, status=200):
    caixa = Caixa.objects.filter(organizacao=organizacao).select_related("coluna__fluxo", "lider").first()
    contexto = {"conta": conta, "documentacao": DOCUMENTACAO, "form_da_conta": form_da_conta or ContaForm(conta=conta)}
    if conta is not None:
        inicial = {"coluna": conta.coluna_id, "lider": conta.lider_id, "pais": conta.pais}
        esperando = Mensagem.objects.filter(conversa__conta=conta, card=None)
        contexto.update(
            form_do_destino=form_do_destino or DestinoForm(organizacao=organizacao, caixa=caixa, initial=inicial),
            endereco=servicos.endereco_dos_avisos(conta),
            sem_https=not settings.ENDERECO_DO_SITE.startswith("https://"),
            sem_coluna=servicos.destino(conta)[0] is None,
            esperando=esperando.aggregate(total=Count("conversa", distinct=True))["total"],
            assinatura_errada=conta.assinatura_recusada_em is not None
            and (conta.chamada_em is None or conta.assinatura_recusada_em > conta.chamada_em),
        )
    return render(request, "whatsapp/configurar.html", contexto, status=status)


@com_organizacao(admin=True, modulo="whatsapp")
def configurar(request, organizacao, membro):
    """The number, what to paste into Meta's page, and where new conversations become cards."""
    conta = servicos.conta_de(organizacao)
    if request.method == "POST" and conta is not None:
        caixa = Caixa.objects.filter(organizacao=organizacao).select_related("coluna__fluxo", "lider").first()
        form = DestinoForm(request.POST, organizacao=organizacao, caixa=caixa)
        if not form.is_valid():
            return _pagina(request, organizacao, conta, form_do_destino=form)
        dados = form.cleaned_data
        servicos.configurar(conta, coluna=dados["coluna"], lider=dados["lider"], pais=dados["pais"], por=request.user)
        messages.success(request, _("Configuração do WhatsApp salva."))
        return redirect("whatsapp:configurar", slug=organizacao.slug)
    return _pagina(request, organizacao, conta)


@require_POST
@com_organizacao(admin=True, modulo="whatsapp")
def conectar(request, organizacao, membro):
    conta = servicos.conta_de(organizacao)
    form = ContaForm(request.POST, conta=conta)
    if form.is_valid():
        try:
            conta = servicos.conectar(organizacao, **form.cleaned_data, por=request.user)
        except ValidationError as erro:
            form.add_error(None, erro)
        else:
            messages.success(request, _("Número %(numero)s conectado.") % {"numero": conta.numero or conta.numero_id})
            return redirect("whatsapp:configurar", slug=organizacao.slug)
    return _pagina(request, organizacao, servicos.conta_de(organizacao), form_da_conta=form)


@require_POST
@com_organizacao(admin=True, modulo="whatsapp")
def atualizar_modelos(request, organizacao, membro):
    conta = get_object_or_404(Conta, organizacao=organizacao)
    try:
        prontos.atualizar(conta)
    except grafo.Recusa as recusa:
        messages.error(request, recusa.mensagem)
    else:
        messages.success(request, _("Lista de modelos atualizada."))
    return redirect("whatsapp:configurar", slug=organizacao.slug)


@require_POST
@com_organizacao(admin=True, modulo="whatsapp")
def desconectar(request, organizacao, membro):
    conta = get_object_or_404(Conta, organizacao=organizacao)
    servicos.desconectar(conta, por=request.user)
    messages.success(request, _("Número desconectado. As mensagens continuam nos cards."))
    return redirect("whatsapp:configurar", slug=organizacao.slug)
