import re

from django.conf import settings
from django.db import models
from django.db.models import F, Func, Q, Value
from django.utils.translation import gettext_lazy as _

from modulos.busca import filtro
from modulos.campos.modelos import CampoBase, OpcaoBase, ValorBase

# with fewer digits, a text is more likely to be a number in a name than a phone
MINIMO_DE_DIGITOS = 4


class GrupoDeContatos(models.Model):
    """A named set of contacts, such as "Clients" or "Suppliers"."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    nome = models.CharField(_("nome"), max_length=60)

    class Meta:
        ordering = ["nome", "pk"]
        verbose_name = _("grupo de contatos")
        constraints = [models.UniqueConstraint(fields=["organizacao", "nome"], name="um_nome_de_grupo_por_organizacao")]

    def __str__(self):
        return self.nome


class ContatoQuerySet(models.QuerySet):
    def buscar(self, texto):
        """The contacts with every word of the text in their name, company, email, notes or custom fields, or with this
        phone number, however it was written."""

        def num_campo(expressao):
            valores = ValorDeContato.objects.filter(Q(texto__regex=expressao) | Q(opcoes__nome__regex=expressao))
            return Q(pk__in=valores.values("contato_id"))

        condicao = filtro(texto, "nome", "empresa__nome", "cargo", "email", "telefone", "observacoes", tambem=num_campo)
        digitos = re.sub(r"\D", "", texto)
        if len(digitos) >= MINIMO_DE_DIGITOS and not any(letra.isalpha() for letra in texto):
            so_digitos = Func(F("telefone"), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")
            return self.alias(digitos_do_telefone=so_digitos).filter(
                condicao | Q(digitos_do_telefone__contains=digitos)
            )
        return self.filter(condicao)


class Contato(models.Model):
    """A client, supplier or partner of the organization, a person or a company, linked to the cards about them.
    It is personal data of someone outside the organization, which answers for it: the contact's page exports and
    deletes it (LGPD, GDPR)."""

    class Tipo(models.TextChoices):
        PESSOA = "pessoa", _("Pessoa")
        EMPRESA = "empresa", _("Empresa")

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    tipo = models.CharField(_("tipo"), max_length=7, choices=Tipo.choices, default=Tipo.PESSOA)
    nome = models.CharField(_("nome"), max_length=120)
    empresa = models.ForeignKey(
        "self",
        verbose_name=_("empresa"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pessoas",
        limit_choices_to={"tipo": "empresa"},
    )
    cargo = models.CharField(_("cargo"), max_length=80, blank=True)
    email = models.EmailField(_("email"), blank=True)
    telefone = models.CharField(_("telefone"), max_length=40, blank=True)
    site = models.URLField(_("site"), blank=True)
    observacoes = models.TextField(_("observações"), blank=True)
    grupos = models.ManyToManyField(GrupoDeContatos, verbose_name=_("grupos"), blank=True, related_name="contatos")
    cards = models.ManyToManyField("trabalho.Card", blank=True, related_name="contatos")
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    objects = ContatoQuerySet.as_manager()

    class Meta:
        ordering = ["nome", "pk"]
        verbose_name = _("contato")
        indexes = [models.Index(fields=["organizacao", "nome"])]

    def __str__(self):
        return self.nome


class CampoDeContato(CampoBase):
    """A custom field of the organization's contacts, such as a document number or the segment of a company."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="campos_de_contato")
    na_lista = models.BooleanField(
        _("mostrar na lista"), default=False, help_text=_("O valor ganha uma coluna na lista de contatos.")
    )

    class Meta(CampoBase.Meta):
        verbose_name = _("campo dos contatos")
        constraints = [models.UniqueConstraint(fields=["organizacao", "nome"], name="um_nome_por_organizacao")]


class OpcaoDeContato(OpcaoBase):
    campo = models.ForeignKey(CampoDeContato, on_delete=models.CASCADE, related_name="opcoes")


class ValorDeContato(ValorBase):
    contato = models.ForeignKey(Contato, on_delete=models.CASCADE, related_name="valores")
    campo = models.ForeignKey(CampoDeContato, on_delete=models.CASCADE, related_name="valores")
    opcoes = models.ManyToManyField(OpcaoDeContato, blank=True, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["contato", "campo"], name="um_valor_por_campo_do_contato")]


class Mensagem(models.Model):
    """An email of a card's conversation with its contacts: one sent from the card, and later the replies that come
    back. It stays with the card, like a comment, when a contact is deleted; only the link to the contact goes."""

    class Direcao(models.TextChoices):
        ENVIADA = "enviada", _("Enviada")
        RECEBIDA = "recebida", _("Recebida")

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    card = models.ForeignKey("trabalho.Card", on_delete=models.CASCADE, related_name="mensagens")
    direcao = models.CharField(_("direção"), max_length=8, choices=Direcao.choices, default=Direcao.ENVIADA)
    # the contacts it went to (or, received, the one it came from)
    contatos = models.ManyToManyField(Contato, blank=True, related_name="mensagens")
    assunto = models.CharField(_("assunto"), max_length=200)
    corpo = models.TextField(_("mensagem"))
    enviada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # the name of the automation that sent it, when it was not a person
    automacao = models.CharField(max_length=80, blank=True)
    enviada_em = models.DateTimeField(auto_now_add=True)
    # the Message-ID header, so the next email of the conversation answers it and mail apps keep them together
    message_id = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["enviada_em", "pk"]
        verbose_name = _("mensagem")
        verbose_name_plural = _("mensagens")

    def __str__(self):
        return self.assunto
