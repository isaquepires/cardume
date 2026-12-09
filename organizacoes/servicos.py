from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from .models import Membro, Organizacao


@transaction.atomic
def criar_organizacao(nome, usuario):
    """Creates the organization with its creator as admin."""
    nome = nome.strip()
    if not nome:
        raise ValidationError(_("A organização precisa de um nome."))
    organizacao = Organizacao.objects.create(nome=nome, slug=Organizacao.slug_livre(nome))
    Membro.objects.create(organizacao=organizacao, usuario=usuario, papel=Membro.Papel.ADMIN)
    return organizacao


def adicionar_membro(organizacao, email, papel=Membro.Papel.MEMBRO):
    """Adds a person who already has a Cardume account to the organization (email invitations come in phase 3)."""
    usuario = get_user_model().objects.filter(email__iexact=email.strip()).first()
    if usuario is None:
        raise ValidationError(
            _("Ninguém com esse e-mail tem conta no Cardume. Peça para a pessoa se cadastrar antes.")
        )
    membro, criado = Membro.objects.get_or_create(organizacao=organizacao, usuario=usuario, defaults={"papel": papel})
    if not criado:
        raise ValidationError(_("%(pessoa)s já faz parte da organização.") % {"pessoa": usuario})
    return membro


def _sobra_um_admin(membro, novo_papel=None):
    if not membro.e_admin or novo_papel == Membro.Papel.ADMIN:
        return True
    outros = Membro.objects.filter(organizacao_id=membro.organizacao_id, papel=Membro.Papel.ADMIN).exclude(pk=membro.pk)
    return outros.exists()


def alterar_papel(membro, papel):
    if papel not in Membro.Papel.values:
        raise ValidationError(_("Papel inválido."))
    if not _sobra_um_admin(membro, papel):
        raise ValidationError(_("A organização precisa de pelo menos um administrador."))
    membro.papel = papel
    membro.save(update_fields=["papel"])


def remover_membro(membro):
    if not _sobra_um_admin(membro):
        raise ValidationError(_("A organização precisa de pelo menos um administrador."))
    membro.delete()
