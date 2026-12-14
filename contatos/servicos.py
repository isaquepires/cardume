"""Contacts and their groups: creating, changing and deleting them, linking them to cards and answering for their
personal data. Deleting and exporting a contact go to the audit log, by its number only, so the log keeps no copy
of a person who asked to be forgotten."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from organizacoes import auditoria
from trabalho import servicos as trabalho

from .models import Contato, GrupoDeContatos

# the timeline keeps the interface's own word, and shows it in each reader's language
CONTATOS = gettext_noop("Contatos")


def _validar(organizacao, campos, grupos):
    empresa = campos.get("empresa")
    if empresa is not None and (empresa.organizacao_id != organizacao.pk or empresa.tipo != Contato.Tipo.EMPRESA):
        raise ValidationError(_("A empresa precisa ser um contato do tipo empresa desta organização."))
    if any(grupo.organizacao_id != organizacao.pk for grupo in grupos):
        raise ValidationError(_("Grupo de outra organização."))


@transaction.atomic
def criar_contato(organizacao, campos, grupos=()):
    _validar(organizacao, campos, grupos)
    contato = Contato.objects.create(organizacao=organizacao, **campos)
    contato.grupos.set(grupos)
    return contato


@transaction.atomic
def alterar_contato(contato, campos, grupos=()):
    _validar(contato.organizacao, campos, grupos)
    if campos.get("empresa") is not None and campos["empresa"].pk == contato.pk:
        raise ValidationError(_("Um contato não pode ser a própria empresa."))
    for campo, valor in campos.items():
        setattr(contato, campo, valor)
    if contato.tipo == Contato.Tipo.EMPRESA:
        contato.empresa, contato.cargo = None, ""
    contato.save()
    contato.grupos.set(grupos)
    return contato


def apagar_contato(contato, *, por=None):
    """Deletes the contact and its links to cards; the cards stay."""
    numero = contato.pk
    contato.delete()
    auditoria.registrar(contato.organizacao, "contato_apagado", por, contato=str(numero))


def exportar_contato(contato, *, por=None):
    """Everything the organization keeps about the contact, ready for JSON, for when they ask for it."""
    auditoria.registrar(contato.organizacao, "contato_exportado", por, contato=str(contato.pk))
    return {
        "tipo": contato.tipo,
        "nome": contato.nome,
        "empresa": contato.empresa.nome if contato.empresa else None,
        "cargo": contato.cargo,
        "email": contato.email,
        "telefone": contato.telefone,
        "site": contato.site,
        "observacoes": contato.observacoes,
        "grupos": [grupo.nome for grupo in contato.grupos.all()],
        "cards": [{"numero": card.numero, "titulo": card.titulo} for card in contato.cards.order_by("numero")],
        "criado_em": contato.criado_em.isoformat(),
        "atualizado_em": contato.atualizado_em.isoformat(),
    }


def vincular(card, contato, autor):
    """Links the contact to the card, with a line in the card's timeline."""
    if contato.organizacao_id != card.organizacao_id:
        raise ValidationError(_("O contato é de outra organização."))
    if not contato.cards.filter(pk=card.pk).exists():
        contato.cards.add(card)
        trabalho.registrar_edicao(card, autor, [CONTATOS])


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
