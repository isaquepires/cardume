"""The client portal: who comes in and how, what each card shows there, the conversations and the requests. What a
contact may see is always asked of `PublicacaoQuerySet.do_contato`."""

import hashlib
import logging
import secrets
from datetime import timedelta
from email.headerregistry import Address
from email.utils import parseaddr

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import F, Min, Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.text import Truncator
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop, ngettext

from arquivos import servicos as arquivos
from contatos import servicos as contatos
from contatos.models import Contato
from modulos.registro import ligado
from organizacoes import auditoria
from organizacoes.dominios import endereco
from trabalho import servicos as trabalho
from trabalho import sinais

from .models import Acesso, Entrada, Novidade, Portal, Publicacao, Recado

logger = logging.getLogger("cardume.portal")

PUBLICOU = gettext_noop("publicou o card no portal do cliente.")
TIROU = gettext_noop("tirou o card do portal do cliente.")
ESCREVEU = gettext_noop("escreveu no portal do cliente.")
RECEBEU = gettext_noop("recebeu mensagens pelo portal do cliente.")
RECEBEU_PEDIDO = gettext_noop("recebeu um pedido pelo portal do cliente.")
# the timeline keeps the interface's own word, and shows it in each reader's language
PORTAL = gettext_noop("Portal do cliente")

# how long the links to come in last: the one asked for on the sign-in page, and the invitation
VALIDADE = timedelta(minutes=30)
VALIDADE_DO_CONVITE = timedelta(days=7)
# links a contact may ask for in an hour, so nobody fills someone's mailbox
ENTRADAS_POR_HORA = 5
# messages and requests a contact may send in an hour
RECADOS_POR_HORA = 30
ARQUIVOS_POR_RECADO = 5
# the card's timeline gets a line for the first message of a stretch, not one for each
INTERVALO_DAS_LINHAS = timedelta(hours=1)
# how long something new waits for the rest to go in the same email, and for whoever wrote it to think again
ESPERA_DO_AVISO = timedelta(minutes=2)
TENTATIVAS = 5
SAL_DOS_AVISOS = "portal.avisos"


def portal_de(organizacao):
    """The organization's choices; a portal never set up has none."""
    return (
        Portal.objects.filter(organizacao=organizacao).select_related("coluna__fluxo", "lider").first()
        or Portal(organizacao=organizacao)
    )


def configurar(portal, *, boas_vindas, coluna, lider, mostrar_etapa, por):
    portal.boas_vindas, portal.coluna, portal.lider, portal.mostrar_etapa = boas_vindas.strip(), coluna, lider, mostrar_etapa
    portal.save()
    auditoria.registrar(portal.organizacao, "portal_configurado", por)


def endereco_do_portal(organizacao):
    return endereco(organizacao, reverse("portal-geral:inicio", args=[organizacao.slug]))


# Coming in


def _enviar(acesso, assunto, modelo, **contexto):
    """Sends the contact an email under the organization's name. Raises what the mail server gives."""
    organizacao = acesso.organizacao
    remetente = parseaddr(settings.DEFAULT_FROM_EMAIL)[1]
    corpo = render_to_string(modelo, {"acesso": acesso, "contato": acesso.contato, "organizacao": organizacao, **contexto})
    EmailMessage(
        subject=" ".join(assunto.split()),
        body=corpo,
        from_email=str(Address(organizacao.nome, addr_spec=remetente)),
        to=[acesso.email],
    ).send()


def _resumo(chave):
    return hashlib.sha256(chave.encode()).hexdigest()


def _nova_entrada(acesso, validade, convite=False):
    """The address of a new link to come in."""
    chave = secrets.token_urlsafe(32)
    Entrada.objects.create(acesso=acesso, resumo=_resumo(chave), convite=convite, vence_em=timezone.now() + validade)
    return endereco(acesso.organizacao, reverse("portal-geral:entrada", args=[acesso.organizacao.slug, chave]))


def dar_acesso(contato, por):
    """Lets the contact into the portal and emails them an invitation; again, sends another one. Returns whether the
    email went out."""
    organizacao, email = contato.organizacao, contato.email.strip().lower()
    if not email:
        raise ValidationError(_("O contato não tem e-mail. Complete o cadastro antes de dar o acesso."))
    with transaction.atomic():
        outro = Acesso.objects.filter(organizacao=organizacao, email=email).exclude(contato=contato).select_related("contato").first()
        if outro is not None and outro.valido:
            raise ValidationError(_("Outro contato já entra no portal com este e-mail: %(nome)s.") % {"nome": outro.contato.nome})
        if outro is not None:
            outro.delete()  # left from when that contact had this address
        acesso = Acesso.objects.filter(contato=contato).first()
        novo = acesso is None or acesso.email != email
        if novo:
            if acesso is not None:
                acesso.delete()
            acesso = Acesso.objects.create(
                organizacao=organizacao, contato=contato, email=email, dado_por=por, idioma=translation.get_language() or ""
            )
            auditoria.registrar(organizacao, "portal_acesso_dado", por, contato=str(contato.pk))
        acesso.entradas.filter(convite=True).delete()
        link = _nova_entrada(acesso, VALIDADE_DO_CONVITE, convite=True)
    try:
        with translation.override(acesso.idioma or settings.LANGUAGE_CODE):
            _enviar(
                acesso,
                _("Seu acesso ao portal de %(organizacao)s") % {"organizacao": organizacao.nome},
                "portal/email/convite.txt",
                endereco=link,
                quem=por.nome_de_exibicao,
                dias=VALIDADE_DO_CONVITE.days,
                portal=endereco_do_portal(organizacao),
            )
    except Exception:
        logger.exception("[ERROR] could not send the portal's invitation to contact %s", contato.pk)
        return False
    return True


def tirar_acesso(contato, por):
    """The contact is out at once, wherever they are signed in. What they wrote stays on the cards."""
    apagados, _detalhe = Acesso.objects.filter(contato=contato).delete()
    if apagados:
        auditoria.registrar(contato.organizacao, "portal_acesso_tirado", por, contato=str(contato.pk))


def pedir_entrada(organizacao, email, assunto=None):
    """Someone wrote their email on the sign-in page, to read `assunto` (a card's number) or anything. Returns a
    function that sends them the link, to be called after the page has answered, or None: neither the answer nor how
    long it takes tells whether the address has access."""
    acesso = (
        Acesso.objects.validos()
        .filter(organizacao=organizacao, email=email.strip().lower())
        .select_related("organizacao", "contato")
        .first()
    )
    if acesso is None:
        return None
    idioma = translation.get_language()  # the one they are reading the page in

    def enviar():
        uma_hora = timezone.now() - timedelta(hours=1)
        if acesso.entradas.filter(convite=False, criada_em__gt=uma_hora).count() >= ENTRADAS_POR_HORA:
            return
        link = _nova_entrada(acesso, VALIDADE) + (f"?assunto={assunto}" if assunto else "")
        try:
            with translation.override(idioma):
                _enviar(
                    acesso,
                    _("Seu link para entrar no portal de %(organizacao)s") % {"organizacao": organizacao.nome},
                    "portal/email/entrada.txt",
                    endereco=link,
                    minutos=int(VALIDADE.total_seconds() // 60),
                )
        except Exception:
            logger.exception("[ERROR] could not send a link to come into the portal of organization %s", organizacao.pk)

    return enviar


def entrada_valida(organizacao, chave):
    """The link's record, while it can be used."""
    entrada = (
        Entrada.objects.filter(resumo=_resumo(chave), vence_em__gt=timezone.now(), acesso__organizacao=organizacao)
        .select_related("acesso__contato", "acesso__organizacao")
        .first()
    )
    return entrada if entrada is not None and entrada.acesso.valido else None


@transaction.atomic
def entrar(organizacao, chave):
    """Uses the link up. Returns the access it opens, or None."""
    entrada = entrada_valida(organizacao, chave)
    if entrada is None or not Entrada.objects.filter(pk=entrada.pk).delete()[0]:
        return None
    acesso = entrada.acesso
    acesso.entrou_em = timezone.now()
    acesso.save(update_fields=["entrou_em"])
    return acesso


# What a card shows


def quem_ve(card):
    """The contacts linked to the card and the people of the companies linked to it, each with whether they can come
    in: "sim", "nao" (no access yet), "mudou" (the email changed since) or "sem_email". A company with no email is left
    out when its people are there."""
    ligados = card.contatos.all()
    pessoas = (
        Contato.objects.filter(organizacao=card.organizacao_id)
        .filter(Q(pk__in=ligados.values("pk")) | Q(empresa__in=ligados.values("pk")))
        .select_related("acesso_ao_portal", "empresa")
        .order_by("nome", "pk")
    )
    empresas = {contato.empresa_id for contato in pessoas}
    return [
        {"contato": contato, "situacao": situacao_do_acesso(contato)}
        for contato in pessoas
        if contato.email.strip() or contato.pk not in empresas
    ]


def situacao_do_acesso(contato):
    acesso = getattr(contato, "acesso_ao_portal", None)
    if acesso is not None and acesso.email == contato.email.strip().lower():
        return "sim"
    if not contato.email.strip():
        return "sem_email"
    return "nao" if acesso is None else "mudou"


def _por_na_fila(card, recado=None):
    """Tells by email, a little later, those who can see the card and want to know."""
    leitores = [pessoa["contato"].acesso_ao_portal for pessoa in quem_ve(card) if pessoa["situacao"] == "sim"]
    Novidade.objects.bulk_create(
        Novidade(acesso=acesso, card=card, recado=recado) for acesso in leitores if acesso.avisos
    )


@transaction.atomic
def publicar(card, por, *, titulo, texto="", fluxo=None, mostrar_prazo=False):
    """Puts the card in the portal, or changes what it shows there."""
    titulo = titulo.strip()
    if not titulo:
        raise ValidationError(_("Escreva o título que o cliente vai ver."))
    if fluxo is not None and not card.vinculos.filter(fluxo=fluxo).exists():
        raise ValidationError(_("O card não está nesse fluxo."))
    publicacao = Publicacao.objects.filter(card=card).first() or Publicacao(card=card, no_ar=False)
    entrou = not publicacao.no_ar
    publicacao.titulo, publicacao.texto = titulo[:200], texto.strip()
    publicacao.fluxo, publicacao.mostrar_prazo = fluxo, mostrar_prazo
    if entrou:
        publicacao.no_ar, publicacao.publicada_por, publicacao.publicada_em = True, por, timezone.now()
    publicacao.save()
    if entrou:
        trabalho.registrar_no_card(card, por, PUBLICOU)
        _por_na_fila(card)
    else:
        trabalho.registrar_edicao(card, por, [PORTAL])
    return publicacao


@transaction.atomic
def tirar_do_portal(card, por):
    """The card leaves the portal; its conversation and what it showed stay, for if it comes back."""
    if Publicacao.objects.filter(card=card, no_ar=True).update(no_ar=False):
        Novidade.objects.filter(card=card).delete()
        trabalho.registrar_no_card(card, por, TIROU)


# The conversation


@transaction.atomic
def escrever(card, por, texto, anexos=()):
    """The team writes to those who see the card in the portal. `anexos` are files of the card. Without `por`, it is
    an automation that writes, in the organization's name."""
    texto = texto.replace("\x00", "").strip()
    if not Publicacao.objects.filter(card=card, no_ar=True).exists():
        raise ValidationError(_("O card não está no portal."))
    if not texto and not anexos:
        raise ValidationError(_("Escreva a mensagem ou escolha um arquivo."))
    if any(arquivo.card_id != card.pk for arquivo in anexos):
        raise ValidationError(_("Escolha arquivos deste card."))
    automacao = "" if por else trabalho.automacao_atual()
    recado = Recado.objects.create(card=card, da_equipe=True, autor=por, automacao=automacao, texto=texto)
    recado.arquivos.set(anexos)
    trabalho.registrar_no_card(card, por, ESCREVEU, a_cada=INTERVALO_DAS_LINHAS)
    _por_na_fila(card, recado)
    return recado


def _receber(acesso, card, texto, envios):
    """Keeps what a contact wrote on a card, with the files they sent."""
    texto = texto.replace("\x00", "").strip()
    if not texto and not envios:
        raise ValidationError(_("Escreva a mensagem ou escolha um arquivo."))
    if len(envios) > ARQUIVOS_POR_RECADO:
        raise ValidationError(_("Mande até %(total)s arquivos por vez.") % {"total": ARQUIVOS_POR_RECADO})
    recado = Recado.objects.create(card=card, da_equipe=False, contato=acesso.contato, texto=texto)
    for envio in envios:
        try:
            recado.arquivos.add(arquivos.enviar(acesso.organizacao, envio, None, card=card))
        except ValidationError as erro:
            if getattr(erro, "code", "") != "cota":
                raise
            # how much room the organization has is not the client's business
            raise ValidationError(_("Não deu para receber os arquivos agora. Mande a mensagem sem eles e avise a equipe.")) from erro
    return recado


def _conferir_limite(acesso):
    # one at a time for each contact, so that many requests at once do not get past the limit
    Acesso.objects.select_for_update().get(pk=acesso.pk)
    uma_hora = timezone.now() - timedelta(hours=1)
    if Recado.objects.filter(contato=acesso.contato, da_equipe=False, criado_em__gt=uma_hora).count() >= RECADOS_POR_HORA:
        raise ValidationError(_("Você já mandou muitas mensagens na última hora. Tente de novo mais tarde."))


@transaction.atomic
def responder(acesso, card, texto, envios=()):
    """A contact writes on a card they see in the portal."""
    _conferir_limite(acesso)
    recado = _receber(acesso, card, texto, envios)
    trabalho.registrar_no_card(card, None, RECEBEU, a_cada=INTERVALO_DAS_LINHAS)
    _avisar_a_equipe(card, "portal.recado", acesso.contato, [card.lider, card.criado_por, *card.equipe.all()], recado)
    return recado


@transaction.atomic
def pedir(acesso, portal, titulo, texto, envios=()):
    """A contact's request becomes a card in the column the organization chose, already in the portal for them. It
    keeps the title they gave, even if the team changes the card's."""
    _conferir_limite(acesso)
    titulo = " ".join(titulo.replace("\x00", "").split())[:200]
    if portal.coluna is None:
        raise ValidationError(_("O portal não está recebendo pedidos agora."))
    if not titulo:
        raise ValidationError(_("Dê um título ao pedido."))
    card = trabalho.criar_card(acesso.organizacao, titulo, None, coluna=portal.coluna, descricao=texto.replace("\x00", "").strip())
    if portal.lider is not None:
        trabalho.editar_card(card, None, lider=portal.lider)
    contatos.vincular(card, acesso.contato, None)
    Publicacao.objects.create(
        card=card,
        titulo=titulo,
        fluxo=portal.coluna.fluxo if portal.mostrar_etapa else None,
        publicada_em=timezone.now(),
    )
    recado = _receber(acesso, card, texto, envios)
    trabalho.registrar_no_card(card, None, RECEBEU_PEDIDO)
    _avisar_a_equipe(card, "portal.pedido", acesso.contato, [card.lider], recado)
    return card


def _avisar_a_equipe(card, tipo, contato, pessoas, recado):
    transaction.on_commit(
        lambda: sinais.aviso.send(
            sender=Recado,
            organizacao=card.organizacao,
            destinatarios=[pessoa for pessoa in pessoas if pessoa is not None],
            tipo=tipo,
            card=card,
            caminho=reverse("portal:card", args=[card.organizacao.slug, card.numero]) + f"#recado-{recado.pk}",
            permissao="portal.ver",
            dados={"remetente": contato.nome},
        )
    )


def apagar_recado(recado, por):
    """Takes a message out of the conversation, on both sides; its files stay on the card."""
    card = recado.card
    recado.delete()
    trabalho.registrar_edicao(card, por, [PORTAL])


# Emails about what is new


def _linhas(acesso, novidades):
    """What the email says, leaving out what the contact no longer sees."""
    visiveis = {
        publicacao.card_id: publicacao for publicacao in Publicacao.objects.do_contato(acesso.contato).select_related("card")
    }
    linhas = []
    for novidade in novidades:
        publicacao = visiveis.get(novidade.card_id)
        if publicacao is None:
            continue
        recado, trecho = novidade.recado, ""
        if recado is None:
            texto = _("“%(titulo)s” agora aparece no portal.") % {"titulo": publicacao.titulo}
        else:
            quem = recado.autor.nome_de_exibicao if recado.autor else acesso.organizacao.nome
            texto = _("%(quem)s escreveu em “%(titulo)s”:") % {"quem": quem, "titulo": publicacao.titulo}
            trecho = Truncator(recado.texto).chars(300) or ", ".join(arquivo.nome for arquivo in recado.arquivos.all())
        caminho = reverse("portal-geral:assunto", args=[acesso.organizacao.slug, publicacao.card.numero])
        linhas.append({"texto": texto, "trecho": trecho, "endereco": endereco(acesso.organizacao, caminho)})
    return linhas


def _avisar(acesso):
    """One email with everything new for the contact. Returns whether it went out."""
    novidades = list(acesso.novidades.select_related("recado__autor", "card").prefetch_related("recado__arquivos"))
    fila = Novidade.objects.filter(pk__in=[novidade.pk for novidade in novidades])
    organizacao = acesso.organizacao
    with translation.override(acesso.idioma or settings.LANGUAGE_CODE):
        linhas = _linhas(acesso, novidades) if acesso.valido and acesso.avisos and ligado(organizacao, "portal") else []
        if not linhas:
            fila.delete()
            return False
        assunto = ngettext(
            "%(total)s novidade no portal de %(organizacao)s", "%(total)s novidades no portal de %(organizacao)s", len(linhas)
        ) % {"total": len(linhas), "organizacao": organizacao.nome}
        parar = reverse("portal-geral:avisos", args=[organizacao.slug, signing.dumps(acesso.pk, salt=SAL_DOS_AVISOS)])
        try:
            _enviar(acesso, assunto, "portal/email/novidades.txt", linhas=linhas, parar=endereco(organizacao, parar))
        except Exception:
            logger.exception("[ERROR] could not tell a contact of organization %s what is new", organizacao.pk)
            fila.filter(tentativas__gte=TENTATIVAS - 1).delete()
            fila.update(tentativas=F("tentativas") + 1)
            return False
    fila.delete()
    return True


def acesso_do_link_dos_avisos(organizacao, assinado):
    """Whose emails the link at the end of them turns off, with no need to come in."""
    try:
        pk = signing.loads(assinado, salt=SAL_DOS_AVISOS)
    except signing.BadSignature:
        return None
    return Acesso.objects.filter(organizacao=organizacao, pk=pk).select_related("contato").first()


def escolher_avisos(acesso, quer):
    acesso.avisos = quer
    acesso.save(update_fields=["avisos"])
    if not quer:
        acesso.novidades.all().delete()


def rodada():
    """Run by the worker: the emails about what is new, and the links nobody used."""
    Entrada.objects.filter(vence_em__lt=timezone.now()).delete()
    esperando = (
        Acesso.objects.annotate(primeira=Min("novidades__criada_em"))
        .filter(primeira__lte=timezone.now() - ESPERA_DO_AVISO)
        .select_related("organizacao__plano", "contato")
    )
    return sum(_avisar(acesso) for acesso in list(esperando))


# Flow templates


def exportar_fluxo(fluxo):
    portal = Portal.objects.filter(organizacao=fluxo.organizacao, coluna__fluxo=fluxo).first()
    if portal is None:
        return None
    return {"coluna": list(fluxo.colunas.order_by("ordem").values_list("pk", flat=True)).index(portal.coluna_id)}


def importar_fluxo(fluxo, dados, por):
    """A flow made from a template that received the portal's requests receives them, if the portal has no column yet."""
    portal = portal_de(fluxo.organizacao)
    colunas = list(fluxo.colunas.order_by("ordem"))
    indice = dados.get("coluna") if isinstance(dados, dict) else None
    if portal.coluna_id is None and isinstance(indice, int) and 0 <= indice < len(colunas):
        portal.coluna = colunas[indice]
        portal.save()


# Personal data


def dados_do_contato(sender, contato, **kwargs):
    """Receiver of contatos.sinais.dados_do_contato: what this module keeps about the contact."""
    acesso = Acesso.objects.filter(contato=contato).first()
    recados = [
        {
            "mensagem": recado.texto,
            "arquivos": [arquivo.nome for arquivo in recado.arquivos.all()],
            "quando": recado.criado_em.isoformat(),
            "card": recado.card.numero,
        }
        for recado in Recado.objects.filter(contato=contato).select_related("card").prefetch_related("arquivos")
    ]
    if acesso is None and not recados:
        return None
    dados = {"recados": recados}
    if acesso is not None:
        dados["acesso"] = {
            "email": acesso.email,
            "desde": acesso.dado_em.isoformat(),
            "entrou_em": acesso.entrou_em.isoformat() if acesso.entrou_em else None,
            "recebe_avisos": acesso.avisos,
            "idioma": acesso.idioma,
        }
    return {"portal_do_cliente": dados}


def dados_pessoais(usuario, organizacoes):
    """What the person wrote to contacts in the portal."""
    recados = Recado.objects.filter(card__organizacao_id__in=organizacoes, autor=usuario).select_related("card__organizacao")
    return [
        {
            "organizacao": recado.card.organizacao.slug,
            "card": recado.card.numero,
            "mensagem": recado.texto,
            "quando": recado.criado_em.isoformat(),
        }
        for recado in recados.order_by("card__organizacao__slug", "criado_em")
    ]
