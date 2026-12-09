import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from modulos.registro import disponiveis, instalados

from .marca import validar_cor, validar_logo
from .models import Logo, Membro, Organizacao, Plano


@transaction.atomic
def criar_organizacao(nome, usuario):
    """Creates the organization with its creator as admin."""
    nome = nome.strip()
    if not nome:
        raise ValidationError(_("A organização precisa de um nome."))
    plano = Plano.objects.filter(padrao=True).first()
    organizacao = Organizacao.objects.create(nome=nome, slug=Organizacao.slug_livre(nome), plano=plano)
    Membro.objects.create(organizacao=organizacao, usuario=usuario, papel=Membro.Papel.ADMIN)
    return organizacao


def adicionar_membro(organizacao, email, papel=Membro.Papel.MEMBRO):
    """Adds a person who already has a Cardume account to the organization (email invitations come in phase 3)."""
    usuario = get_user_model().objects.filter(email__iexact=email.strip()).first()
    if usuario is None:
        raise ValidationError(
            _("Ninguém com esse e-mail tem conta no %(produto)s. Peça para a pessoa se cadastrar antes.")
            % {"produto": settings.MARCA_NOME}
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


@transaction.atomic
def alterar_marca(organizacao, *, nome=None, cor=None, logo=None, remover_logo=False):
    """Changes the organization's name and brand. `cor` empty goes back to the installation's color; `logo` is an
    uploaded file, checked by marca.validar_logo."""
    campos = []
    if nome is not None:
        nome = nome.strip()
        if not nome:
            raise ValidationError(_("A organização precisa de um nome."))
        organizacao.nome = nome
        campos.append("nome")
    if cor is not None:
        organizacao.cor = validar_cor(cor) if cor.strip() else ""
        campos.append("cor")
    if logo is not None:
        conteudo, tipo = validar_logo(logo)
        Logo.objects.update_or_create(organizacao=organizacao, defaults={"conteudo": conteudo, "tipo": tipo})
        # the logo's address carries the version and is cached for good, so a version is never reused
        organizacao.versao_do_logo = max(organizacao.versao_do_logo + 1, int(time.time()))
        campos.append("versao_do_logo")
    elif remover_logo and organizacao.versao_do_logo:
        Logo.objects.filter(organizacao=organizacao).delete()
        organizacao.versao_do_logo = 0
        campos.append("versao_do_logo")
    if campos:
        organizacao.save(update_fields=campos)


def escolher_modulos(organizacao, codigos):
    """Turns on the given modules of the organization's plan and turns off its other ones. The choices about modules
    outside the plan stay stored, for when the plan includes them again."""
    codigos = set(codigos)
    desconhecidos = codigos - {modulo.codigo for modulo in instalados()}
    if desconhecidos:
        raise ValidationError(_("Módulo desconhecido: %(codigos)s.") % {"codigos": ", ".join(sorted(desconhecidos))})
    do_plano = {modulo.codigo for modulo in disponiveis(organizacao)}
    if codigos - do_plano:
        raise ValidationError(
            _("Fora do plano da organização: %(codigos)s.") % {"codigos": ", ".join(sorted(codigos - do_plano))}
        )
    estado = {**organizacao.estado_dos_modulos, **{codigo: codigo in codigos for codigo in do_plano}}
    organizacao.estado_dos_modulos = dict(sorted(estado.items()))
    organizacao.save(update_fields=["estado_dos_modulos"])
