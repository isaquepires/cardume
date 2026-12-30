import secrets

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _


def _chave():
    return secrets.token_urlsafe(24)


class Portal(models.Model):
    """What the organization chose for its portal. Without a row, the portal has no welcome text and takes no
    requests."""

    organizacao = models.OneToOneField("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    boas_vindas = models.TextField(_("texto de abertura"), max_length=2000, blank=True)
    # where requests become cards; without it, the portal takes none
    coluna = models.ForeignKey("trabalho.Coluna", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    lider = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # whether who made a request sees the column its card is in
    mostrar_etapa = models.BooleanField(default=False)


class AcessoQuerySet(models.QuerySet):
    def validos(self):
        """An access belongs to an email address: when the contact's changes, it waits to be given again, so that
        whoever changes a contact does not choose who comes in."""
        return self.filter(email__iexact=F("contato__email"))


class Acesso(models.Model):
    """A contact's way into the portal. Contacts are not users of Cardume: they have no password and no place in the
    organization, and come in with a link sent to their email."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    contato = models.OneToOneField("contatos.Contato", on_delete=models.CASCADE, related_name="acesso_ao_portal")
    # the address it was given to, in lowercase
    email = models.EmailField()
    # what the browser's session keeps: another one ends every session
    chave = models.CharField(max_length=40, default=_chave, editable=False)
    # whether they want emails about what is new
    avisos = models.BooleanField(default=True)
    idioma = models.CharField(max_length=10, blank=True)
    dado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    dado_em = models.DateTimeField(auto_now_add=True)
    entrou_em = models.DateTimeField(null=True, blank=True)

    objects = AcessoQuerySet.as_manager()

    class Meta:
        ordering = ["contato__nome", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["organizacao", "email"], name="um_acesso_por_email_no_portal"),
        ]

    @property
    def valido(self):
        return self.email == self.contato.email.strip().lower()


class Entrada(models.Model):
    """A link to come in, sent by email. It works once, and only its hash is kept."""

    acesso = models.ForeignKey(Acesso, on_delete=models.CASCADE, related_name="entradas")
    resumo = models.CharField(max_length=64, unique=True)
    convite = models.BooleanField(default=False)
    criada_em = models.DateTimeField(auto_now_add=True)
    vence_em = models.DateTimeField()


class PublicacaoQuerySet(models.QuerySet):
    def do_contato(self, contato):
        """What the contact sees in the portal: the published cards linked to them or to the company they are from."""
        donos = [contato.pk] + ([contato.empresa_id] if contato.empresa_id else [])
        cards = contato.cards.through.objects.filter(contato_id__in=donos).values("card_id")
        return self.filter(no_ar=True, card__organizacao=contato.organizacao_id, card_id__in=cards)


class Publicacao(models.Model):
    """What a card shows in the portal. Nothing of the card gets there on its own: the title and the text are written
    for the client, and the stage and the due date only show if the team says so."""

    card = models.OneToOneField("trabalho.Card", on_delete=models.CASCADE, related_name="publicacao")
    no_ar = models.BooleanField(default=True)
    titulo = models.CharField(_("título no portal"), max_length=200)
    texto = models.TextField(_("texto para o cliente"), max_length=10000, blank=True)
    # the flow whose column shows as the stage
    fluxo = models.ForeignKey("trabalho.Fluxo", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    mostrar_prazo = models.BooleanField(_("mostrar o prazo do card"), default=False)
    publicada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # since when it shows: what happened to the card before stays with the team
    publicada_em = models.DateTimeField()

    objects = PublicacaoQuerySet.as_manager()

    def __str__(self):
        return self.titulo


class Recado(models.Model):
    """A message of a card's conversation in the portal, from the team or from a contact. It stays with the card when
    the contact is deleted; only the link to them goes."""

    card = models.ForeignKey("trabalho.Card", on_delete=models.CASCADE, related_name="recados_do_portal")
    da_equipe = models.BooleanField()
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    contato = models.ForeignKey(
        "contatos.Contato", null=True, blank=True, on_delete=models.SET_NULL, related_name="recados_do_portal"
    )
    # the name of the automation that wrote it, when it was not a person
    automacao = models.CharField(max_length=80, blank=True)
    texto = models.TextField(_("mensagem"), max_length=10000, blank=True)
    # of the card's files, the ones this message shows in the portal
    arquivos = models.ManyToManyField("arquivos.Arquivo", blank=True, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criado_em", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(da_equipe=True, contato=None) | Q(da_equipe=False, autor=None), name="recado_de_um_dos_lados"
            ),
        ]


class Novidade(models.Model):
    """Something a contact is to be told about by email, waiting for the worker: a message of the team or, without
    one, a card that was published."""

    acesso = models.ForeignKey(Acesso, on_delete=models.CASCADE, related_name="novidades")
    card = models.ForeignKey("trabalho.Card", on_delete=models.CASCADE, related_name="+")
    recado = models.ForeignKey(Recado, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    tentativas = models.PositiveSmallIntegerField(default=0)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criada_em", "pk"]
