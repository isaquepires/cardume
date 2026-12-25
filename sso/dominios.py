"""Confirming that an email domain is the organization's, with a TXT record in the domain's DNS."""

import logging

import dns.exception
import dns.resolver
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from organizacoes import auditoria
from organizacoes.marca import DOMINIO

from .models import Dominio

logger = logging.getLogger(__name__)

MAXIMO_DE_DOMINIOS = 20
TEMPO_LIMITE = 6


def do_email(email):
    """The domain of an email, in lowercase ("" when there is none)."""
    return email.strip().lower().rpartition("@")[2] if "@" in email else ""


def textos_do_dns(nome):
    """The TXT records of the name."""
    try:
        resposta = dns.resolver.resolve(nome, "TXT", lifetime=TEMPO_LIMITE)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException as erro:
        logger.info("Could not read the TXT records of %s: %s", nome, erro)
        raise ValidationError(_("Não deu para consultar o DNS agora. Tente de novo daqui a pouco.")) from None
    return [b"".join(registro.strings).decode("utf-8", "replace").strip() for registro in resposta]


def adicionar(organizacao, nome, por):
    nome = nome.strip().lower().rstrip(".").removeprefix("@")
    try:
        nome = nome.encode("idna").decode()
    except UnicodeError:
        raise ValidationError(_("Digite um domínio como suaempresa.com.br.")) from None
    if not DOMINIO.match(nome):
        raise ValidationError(_("Digite um domínio como suaempresa.com.br."))
    if organizacao.dominios_de_email.count() >= MAXIMO_DE_DOMINIOS:
        raise ValidationError(_("A organização já tem %(n)s domínios.") % {"n": MAXIMO_DE_DOMINIOS})
    dominio, criado = Dominio.objects.get_or_create(organizacao=organizacao, nome=nome)
    if not criado:
        raise ValidationError(_("Este domínio já está na lista."))
    return dominio


@transaction.atomic
def conferir(dominio, por):
    """Looks for the domain's record and confirms it. A domain another organization had confirmed changes hands when
    that one's record is gone: whoever answers for the DNS today is the owner."""
    textos = textos_do_dns(dominio.registro_dns)
    if dominio.texto_dns not in textos:
        raise ValidationError(
            _("O registro ainda não aparece em %(nome)s. O DNS pode levar algumas horas para mostrar a mudança.")
            % {"nome": dominio.registro_dns}
        )
    outro = (
        Dominio.objects.select_for_update().filter(nome=dominio.nome, confirmado_em__isnull=False).exclude(pk=dominio.pk)
    ).first()
    if outro is not None:
        if outro.texto_dns in textos:
            raise ValidationError(_("Outra organização já confirmou este domínio."))
        outro.confirmado_em = None
        outro.save(update_fields=["confirmado_em"])
        auditoria.registrar(outro.organizacao, "sso_dominio_perdido", None, dominio=outro.nome)
    if dominio.confirmado_em is None:
        dominio.confirmado_em = timezone.now()
        dominio.save(update_fields=["confirmado_em"])
        auditoria.registrar(dominio.organizacao, "sso_dominio_confirmado", por, dominio=dominio.nome)
    return dominio


@transaction.atomic
def apagar(dominio, por):
    organizacao, nome = dominio.organizacao, dominio.nome
    dominio.delete()
    auditoria.registrar(organizacao, "sso_dominio_apagado", por, dominio=nome)
