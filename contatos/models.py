from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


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
        texto = texto.strip()
        if not texto:
            return self
        return self.filter(
            Q(nome__icontains=texto) | Q(email__icontains=texto) | Q(telefone__icontains=texto)
            | Q(empresa__nome__icontains=texto)
        )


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
