import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from organizacoes.models import Membro, Organizacao, Perfil


def novo_codigo():
    return secrets.token_hex(16)


class Dominio(models.Model):
    """An email domain of the organization. Only once it is confirmed, by a DNS record or by whoever runs the
    installation, may the organization's provider say who the people with emails in it are: without that, an admin
    could set up a provider of their own and sign in as anyone in the installation."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="dominios_de_email")
    nome = models.CharField(_("domínio"), max_length=253)
    codigo = models.CharField(max_length=32, default=novo_codigo, editable=False)
    confirmado_em = models.DateTimeField(_("confirmado em"), null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = _("domínio de e-mail")
        verbose_name_plural = _("domínios de e-mail")
        constraints = [
            models.UniqueConstraint(fields=["organizacao", "nome"], name="sso_dominio_unico_na_organizacao"),
            models.UniqueConstraint(
                fields=["nome"],
                condition=Q(confirmado_em__isnull=False),
                name="sso_dominio_confirmado_por_uma_so",
                violation_error_message=_("Outra organização já confirmou este domínio."),
            ),
        ]

    def __str__(self):
        return self.nome

    @classmethod
    def confirmados(cls, organizacao_id):
        """The names of the organization's confirmed domains."""
        dela = cls.objects.filter(organizacao_id=organizacao_id, confirmado_em__isnull=False)
        return set(dela.values_list("nome", flat=True))

    @property
    def registro_dns(self):
        """The name of the TXT record that confirms the domain."""
        return f"_cardume.{self.nome}"

    @property
    def texto_dns(self):
        return f"cardume={self.codigo}"


class ContaDaEmpresa(models.Model):
    """The provider where the organization's people have their company accounts, and how they come in through it."""

    class Tipo(models.TextChoices):
        GOOGLE = "google", _("Google Workspace")
        MICROSOFT = "microsoft", _("Microsoft Entra ID")
        OIDC = "oidc", _("Outro provedor (OpenID Connect)")
        SAML = "saml", _("Outro provedor (SAML)")

    organizacao = models.OneToOneField(Organizacao, on_delete=models.CASCADE, related_name="conta_da_empresa")
    tipo = models.CharField(_("provedor"), max_length=10, choices=Tipo.choices)
    # the provider's address ("issuer"; SAML's entity ID): Google's is always the same and Microsoft's carries the
    # company's directory
    emissor = models.CharField(_("endereço do provedor"), max_length=500)
    # how the provider knows Cardume; in SAML, our own entity ID, kept as it was when the provider was set up
    cliente = models.CharField(_("ID do cliente"), max_length=255)
    segredo = models.CharField(_("segredo do cliente"), max_length=500, blank=True)
    # SAML only: where its metadata is published (blank when an admin pasted the document) and what was read from it
    metadados = models.URLField(_("endereço dos metadados"), max_length=500, blank=True)
    entrada_saml = models.CharField(max_length=500, blank=True, editable=False)
    certificados = models.JSONField(default=list, blank=True, editable=False)
    # when an admin last went through the provider and back with this setup; it is only turned on after that
    testada_em = models.DateTimeField(null=True, blank=True)
    ativa = models.BooleanField(_("ligada"), default=False)
    obrigatoria = models.BooleanField(_("obrigatória"), default=False)
    # whoever signs in with the company's account and is not in the organization yet joins it, with this profile
    entrada_automatica = models.BooleanField(_("entrada automática"), default=False)
    papel = models.CharField(_("papel"), max_length=12, choices=Membro.Papel.choices, default=Membro.Papel.MEMBRO)
    # a custom profile that is deleted turns the automatic joining into a guest's, the one that sees the least
    perfil = models.ForeignKey(Perfil, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name = _("conta da empresa")
        verbose_name_plural = _("contas da empresa")

    def __str__(self):
        return f"{self.organizacao}: {self.get_tipo_display()}"

    @property
    def nome_do_provedor(self):
        """The provider's name for what is stored, the same in every language."""
        return {self.Tipo.OIDC: "OpenID Connect", self.Tipo.SAML: "SAML"}.get(self.tipo) or str(self.get_tipo_display())

    @property
    def valor_do_acesso(self):
        """The profile for who joins, as organizacoes.servicos reads it: a role, or "perfil:<id>"."""
        if self.papel == Membro.Papel.PERSONALIZADO:
            return f"perfil:{self.perfil_id}" if self.perfil_id else Membro.Papel.CONVIDADO.value
        return self.papel

    @property
    def dominios(self):
        return Dominio.confirmados(self.organizacao_id)


class Vinculo(models.Model):
    """Who, in Cardume, is the person the provider knows by this identifier: it stays the same when their name or
    email changes there."""

    conta = models.ForeignKey(ContaDaEmpresa, on_delete=models.CASCADE, related_name="vinculos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    identificador = models.CharField(max_length=255)
    criado_em = models.DateTimeField(auto_now_add=True)
    usado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conta", "identificador"], name="sso_vinculo_por_identificador"),
            models.UniqueConstraint(fields=["conta", "usuario"], name="sso_vinculo_por_pessoa"),
        ]

    def __str__(self):
        return f"{self.usuario} ({self.conta})"
