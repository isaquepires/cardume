"""Sending and deleting files, within the size limit of each file and the organization's storage quota."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.template.defaultfilters import filesizeformat
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from modulos.busca import Achado, filtro, grupo
from trabalho import servicos as trabalho
from trabalho.models import Card

from . import imagens
from .models import Arquivo, Capa, Conteudo

# the timeline keeps the interface's own words, and shows them in each reader's language
ARQUIVOS = gettext_noop("Arquivos")
IMAGEM_DE_CAPA = gettext_noop("Imagem de capa")
MB = 1024 * 1024


def cota(organizacao):
    """The organization's storage quota, in bytes: its plan's, or the installation's."""
    plano = organizacao.plano
    megas = plano.cota_de_arquivos_mb if plano is not None and plano.cota_de_arquivos_mb is not None else settings.ARQUIVOS_COTA_MB
    return megas * MB


def buscar(membro, texto, limite):
    """What the organization's search finds among the files: those of the cards the person sees and, with
    "arquivos.ver", the organization's own."""
    slug = membro.organizacao.slug
    ao_alcance = Q(card__in=Card.objects.visiveis_para(membro))
    if membro.pode("arquivos.ver"):
        ao_alcance |= Q(card__isnull=True)
    arquivos = Arquivo.objects.filter(filtro(texto, "nome"), ao_alcance, organizacao=membro.organizacao)

    def achado(arquivo):
        card = arquivo.card
        return Achado(
            arquivo.nome,
            reverse("arquivos:baixar", args=[slug, arquivo.pk]),
            onde=f"#{card.numero} {card.titulo}" if card else _("Arquivos da organização"),
            url_de_onde=reverse("trabalho:card", args=[slug, card.numero]) if card else reverse("arquivos:lista", args=[slug]),
        )

    yield grupo("arquivos", _("Arquivos"), arquivos.select_related("card"), limite, achado)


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


def usar_na_capa(arquivo, por):
    """Puts the picture on the face of its card, in place of the one there."""
    if arquivo.card is None:
        raise ValidationError(_("Só uma imagem de um card pode ir na capa dele."))
    imagem = imagens.reduzir(bytes(arquivo.conteudo.dados))
    if imagem is None:
        raise ValidationError(
            _("%(nome)s não pode ir na capa. Use uma imagem PNG, JPEG ou WebP de até 16 megapixels.") % {"nome": arquivo.nome}
        )
    Capa.objects.update_or_create(card=arquivo.card, defaults={"arquivo": arquivo, "imagem": imagem})
    trabalho.registrar_edicao(arquivo.card, por, [IMAGEM_DE_CAPA])


def tirar_da_capa(arquivo, por):
    apagadas, _por_modelo = Capa.objects.filter(arquivo=arquivo).delete()
    if apagadas:
        trabalho.registrar_edicao(arquivo.card, por, [IMAGEM_DE_CAPA])


def imagens_da_capa(organizacao, vinculos):
    """The address of the picture on each card face that has one (see `Modulo.imagens_da_capa`)."""
    capas = dict(
        Capa.objects.filter(card_id__in={vinculo.card_id for vinculo in vinculos}).values_list("card_id", "arquivo_id")
    )
    for vinculo in vinculos:
        if vinculo.card_id in capas:
            yield vinculo, reverse("arquivos:capa", args=[organizacao.slug, capas[vinculo.card_id]])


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
