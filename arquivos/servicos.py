"""Sending and deleting files, within the size limit of each file and the organization's storage quota."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.template.defaultfilters import filesizeformat
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from trabalho import servicos as trabalho

from .models import Arquivo, Conteudo

# the timeline keeps the interface's own word, and shows it in each reader's language
ARQUIVOS = gettext_noop("Arquivos")
MB = 1024 * 1024


def cota(organizacao):
    """The organization's storage quota, in bytes: its plan's, or the installation's."""
    plano = organizacao.plano
    megas = plano.cota_de_arquivos_mb if plano is not None and plano.cota_de_arquivos_mb is not None else settings.ARQUIVOS_COTA_MB
    return megas * MB


def usado(organizacao):
    return Arquivo.objects.filter(organizacao=organizacao).aggregate(total=Sum("tamanho"))["total"] or 0


@transaction.atomic
def enviar(organizacao, envio, por, *, card=None):
    """Keeps an uploaded file, of the card or of the organization. Refuses it past the size limit or the quota (a
    ValidationError with the code "cota")."""
    if card is not None and card.organizacao_id != organizacao.pk:
        raise ValidationError(_("O card é de outra organização."))
    limite = settings.ARQUIVOS_TAMANHO_MAXIMO_MB * MB
    if envio.size > limite:
        raise ValidationError(
            _("%(nome)s passa do tamanho máximo de %(limite)s.") % {"nome": envio.name, "limite": filesizeformat(limite)}
        )
    livre = cota(organizacao) - usado(organizacao)
    if envio.size > livre:
        raise ValidationError(
            _("Não há espaço para %(nome)s: a organização tem %(livre)s livres.")
            % {"nome": envio.name, "livre": filesizeformat(max(livre, 0))},
            code="cota",
        )
    arquivo = Arquivo.objects.create(
        organizacao=organizacao,
        card=card,
        nome=envio.name[:200],
        tipo=(getattr(envio, "content_type", "") or "")[:100],
        tamanho=envio.size,
        enviado_por=por,
    )
    Conteudo.objects.create(arquivo=arquivo, dados=b"".join(envio.chunks()))
    if card is not None:
        trabalho.registrar_edicao(card, por, [ARQUIVOS])
    return arquivo


def apagar(arquivo, por):
    card = arquivo.card
    arquivo.delete()
    if card is not None:
        trabalho.registrar_edicao(card, por, [ARQUIVOS])


def dados_pessoais(usuario, organizacoes):
    """The files the person sent: their names and when, not their contents."""
    arquivos = Arquivo.objects.filter(enviado_por=usuario, organizacao_id__in=organizacoes).select_related(
        "organizacao", "card"
    )
    return [
        {
            "organizacao": arquivo.organizacao.slug,
            "card": arquivo.card.numero if arquivo.card else None,
            "nome": arquivo.nome,
            "tamanho": arquivo.tamanho,
            "enviado_em": arquivo.enviado_em.isoformat(),
        }
        for arquivo in arquivos.order_by("enviado_em")
    ]
