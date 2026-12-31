"""Contacts and their groups: creating, changing and deleting them, linking them to cards and answering for their
personal data. Deleting and exporting a contact go to the audit log, by its number only, so the log keeps no copy
of a person who asked to be forgotten."""

from datetime import timedelta
from email.headerregistry import Address
from email.utils import make_msgid, parseaddr

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from modulos import Detalhe
from organizacoes import auditoria
from trabalho import servicos as trabalho

from . import campos as campos_proprios
from . import sinais
from .models import Contato, GrupoDeContatos, Mensagem

# the timeline keeps the interface's own word, and shows it in each reader's language
CONTATOS = gettext_noop("Contatos")
ENVIOU = gettext_noop("enviou um e-mail aos contatos: “%(assunto)s”.")
# how many emails an organization may send from its cards in an hour, so an account taken over cannot spam
LIMITE_POR_HORA = 60


def detalhes_da_capa(vinculos):
    """The names of each card's contacts, on its face, for the members who may see the contacts."""
    cards = {vinculo.card_id for vinculo in vinculos}
    ligacoes = Contato.cards.through.objects.filter(card__in=cards).order_by("contato__nome", "contato__pk")
    nomes = {}
    for card, nome in ligacoes.values_list("card_id", "contato__nome"):
        nomes.setdefault(card, []).append(nome)
    for vinculo in vinculos:
        if vinculo.card_id in nomes:
            yield vinculo, Detalhe(_("Contatos"), ", ".join(nomes[vinculo.card_id]), permissao="contatos.ver")


def _validar(organizacao, campos, grupos):
    empresa = campos.get("empresa")
    if empresa is not None and (empresa.organizacao_id != organizacao.pk or empresa.tipo != Contato.Tipo.EMPRESA):
        raise ValidationError(_("A empresa precisa ser um contato do tipo empresa desta organização."))
    if any(grupo.organizacao_id != organizacao.pk for grupo in grupos):
        raise ValidationError(_("Grupo de outra organização."))


@transaction.atomic
def criar_contato(organizacao, campos, grupos=(), valores=None):
    """Creates a contact. `valores` are its custom fields', as {field: value}."""
    _validar(organizacao, campos, grupos)
    contato = Contato.objects.create(organizacao=organizacao, **campos)
    contato.grupos.set(grupos)
    if valores:
        campos_proprios.salvar_valores(contato, valores)
    return contato


@transaction.atomic
def alterar_contato(contato, campos, grupos=(), valores=None):
    _validar(contato.organizacao, campos, grupos)
    if campos.get("empresa") is not None and campos["empresa"].pk == contato.pk:
        raise ValidationError(_("Um contato não pode ser a própria empresa."))
    for campo, valor in campos.items():
        setattr(contato, campo, valor)
    if contato.tipo == Contato.Tipo.EMPRESA:
        contato.empresa, contato.cargo = None, ""
    contato.save()
    contato.grupos.set(grupos)
    if valores:
        campos_proprios.salvar_valores(contato, valores)
    return contato


def apagar_contato(contato, *, por=None):
    """Deletes the contact and its links to cards; the cards stay."""
    numero = contato.pk
    contato.delete()
    auditoria.registrar(contato.organizacao, "contato_apagado", por, contato=str(numero))


def exportar_contato(contato, *, por=None):
    """Everything the organization keeps about the contact, ready for JSON, for when they ask for it."""
    auditoria.registrar(contato.organizacao, "contato_exportado", por, contato=str(contato.pk))
    dados = {
        "tipo": contato.tipo,
        "nome": contato.nome,
        "empresa": contato.empresa.nome if contato.empresa else None,
        "cargo": contato.cargo,
        "email": contato.email,
        "telefone": contato.telefone,
        "site": contato.site,
        "observacoes": contato.observacoes,
        "grupos": [grupo.nome for grupo in contato.grupos.all()],
        "campos": campos_proprios.exportar(contato),
        "emails": [
            {
                "direcao": mensagem.direcao,
                "assunto": mensagem.assunto,
                "mensagem": mensagem.corpo,
                "quando": mensagem.enviada_em.isoformat(),
                "card": mensagem.card.numero,
            }
            for mensagem in contato.mensagens.select_related("card")
        ],
        "cards": [{"numero": card.numero, "titulo": card.titulo} for card in contato.cards.order_by("numero")],
        "criado_em": contato.criado_em.isoformat(),
        "atualizado_em": contato.atualizado_em.isoformat(),
    }
    for _receptor, parte in sinais.dados_do_contato.send(sender=Contato, contato=contato):
        dados.update(parte or {})
    return dados


def vincular(card, contato, autor):
    """Links the contact to the card, with a line in the card's timeline."""
    if contato.organizacao_id != card.organizacao_id:
        raise ValidationError(_("O contato é de outra organização."))
    if not contato.cards.filter(pk=card.pk).exists():
        contato.cards.add(card)
        trabalho.registrar_edicao(card, autor, [CONTATOS])


def copiar_card(card, copia, membro, *, prazos=False):
    """The copy of a card has the same contacts, when whoever copies may see them."""
    if membro.pode("contatos.ver"):
        copia.contatos.add(*card.contatos.all())


def desvincular(card, contato, autor):
    if contato.cards.filter(pk=card.pk).exists():
        contato.cards.remove(card)
        trabalho.registrar_edicao(card, autor, [CONTATOS])


def criar_grupo(organizacao, nome):
    nome = nome.strip()[:60]
    if not nome:
        raise ValidationError(_("O grupo precisa de um nome."))
    if GrupoDeContatos.objects.filter(organizacao=organizacao, nome__iexact=nome).exists():
        raise ValidationError(_("Já existe um grupo com esse nome."))
    return GrupoDeContatos.objects.create(organizacao=organizacao, nome=nome)


def apagar_grupo(grupo):
    """Deletes the group; its contacts stay."""
    grupo.delete()


def endereco_de_resposta(card, por):
    """Where replies to the card's emails go: the address a module gives (the service inbox's), or else the sender's.
    An automation's go to the card's lead; "" when there is none, and replies go to the installation's address."""
    respostas = [valor for _receptor, valor in sinais.endereco_de_resposta.send(sender=Mensagem, card=card, por=por) if valor]
    por = por or card.lider
    return respostas[0] if respostas else por.email if por else ""


def enviar_email(card, contatos, assunto, corpo, por, *, copia=True):
    """Sends an email from the card to some of its contacts, keeps it in the card's conversation and writes a line
    in the card's timeline. It goes from the installation's address, under the sender's name and the organization's;
    replies go to the service inbox when there is one, or else to the sender, who gets a copy if they want. Without
    `por`, it is an automation's, in the organization's name. Raises ValidationError when it cannot go."""
    organizacao = card.organizacao
    contatos = [contato for contato in contatos if contato.email]
    ligados = set(card.contatos.values_list("pk", flat=True))
    if not contatos or any(contato.pk not in ligados for contato in contatos):
        raise ValidationError(_("Escolha contatos deste card que tenham e-mail."))
    assunto, corpo = " ".join(assunto.split())[:200], corpo.strip()
    if not assunto or not corpo:
        raise ValidationError(_("Escreva o assunto e a mensagem."))
    uma_hora = timezone.now() - timedelta(hours=1)
    if Mensagem.objects.filter(organizacao=organizacao, direcao=Mensagem.Direcao.ENVIADA, enviada_em__gte=uma_hora).count() >= LIMITE_POR_HORA:
        raise ValidationError(_("A organização já mandou muitos e-mails na última hora. Tente de novo mais tarde."))

    endereco = parseaddr(settings.DEFAULT_FROM_EMAIL)[1]
    message_id = make_msgid(domain=endereco.rpartition("@")[2] or None)
    cabecalhos = {"Message-ID": message_id}
    anterior = card.mensagens.exclude(message_id="").order_by("-enviada_em", "-pk").first()
    if anterior is not None:
        cabecalhos.update({"In-Reply-To": anterior.message_id, "References": anterior.message_id})
    remetente = f"{por.nome_de_exibicao} ({organizacao.nome})" if por else organizacao.nome
    assinatura = f"{por.nome_de_exibicao}\n{organizacao.nome}" if por else organizacao.nome
    resposta = endereco_de_resposta(card, por)
    email = EmailMessage(
        subject=assunto,
        body=f"{corpo}\n\n-- \n{assinatura}\n",
        from_email=str(Address(remetente, addr_spec=endereco)),
        to=[str(Address(contato.nome, addr_spec=contato.email)) for contato in contatos],
        bcc=[por.email] if copia and por else [],
        reply_to=[resposta] if resposta else [],
        headers=cabecalhos,
    )
    try:
        email.send()
    except Exception as erro:
        raise ValidationError(_("O e-mail não saiu: o servidor de e-mail não aceitou. Tente de novo em instantes.")) from erro
    with transaction.atomic():
        mensagem = Mensagem.objects.create(
            organizacao=organizacao,
            card=card,
            assunto=assunto,
            corpo=corpo,
            enviada_por=por,
            automacao="" if por else trabalho.automacao_atual(),
            message_id=message_id,
        )
        mensagem.contatos.set(contatos)
        trabalho.registrar_no_card(card, por, ENVIOU, assunto=assunto)
    return mensagem
