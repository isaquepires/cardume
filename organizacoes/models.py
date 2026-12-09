from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.http.request import validate_host
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from .marca import validar_cor, validar_dominio


class Plano(models.Model):
    """The modules an organization may use, set by whoever runs the installation, so it can offer plans. The
    organization's admins then turn on or off only those (see docs/ARCHITECTURE.md, "Modules")."""

    nome = models.CharField(_("nome"), max_length=60, unique=True)
    modulos = models.JSONField(_("módulos"), default=list, blank=True)
    padrao = models.BooleanField(
        _("plano padrão"),
        default=False,
        help_text=_("Organizações novas recebem este plano. Sem plano padrão, elas podem usar todos os módulos."),
    )

    class Meta:
        verbose_name = _("plano")
        verbose_name_plural = _("planos")
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint(
                fields=["padrao"],
                condition=models.Q(padrao=True),
                name="um_so_plano_padrao",
                violation_error_message=_("Já existe um plano padrão."),
            )
        ]

    def __str__(self):
        return self.nome


class Organizacao(models.Model):
    """The workspace of a company or team. All domain data belongs to an organization."""

    nome = models.CharField(_("nome"), max_length=120)
    slug = models.SlugField(_("endereço"), max_length=60, unique=True)
    ultimo_numero_de_card = models.PositiveIntegerField(default=0, editable=False)
    criada_em = models.DateTimeField(auto_now_add=True)
    # the brand: a main color (#rrggbb) and a logo, both optional (see marca.py)
    cor = models.CharField(_("cor principal"), max_length=7, blank=True, validators=[validar_cor])
    versao_do_logo = models.PositiveIntegerField(default=0, editable=False)  # 0: no logo; changes with each new logo
    # which modules the admins turned on or off ({code: true/false}); a module left out follows its default
    estado_dos_modulos = models.JSONField(default=dict, blank=True, editable=False)
    plano = models.ForeignKey(
        Plano,
        verbose_name=_("plano"),
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="organizacoes",
        help_text=_("Os módulos que a organização pode usar. Sem plano, ela pode usar todos os módulos instalados."),
    )
    # the organization's own address (DOMINIOS_PROPRIOS); set by whoever runs the installation, in the admin
    dominio = models.CharField(
        _("domínio próprio"),
        max_length=253,
        unique=True,
        null=True,
        blank=True,
        validators=[validar_dominio],
        help_text=_("Como projetos.suaempresa.com.br. O DNS dele precisa apontar para este servidor."),
    )

    class Meta:
        verbose_name = _("organização")
        verbose_name_plural = _("organizações")
        ordering = ["nome"]

    def __str__(self):
        return self.nome

    def clean(self):
        if self.cor:
            self.cor = self.cor.strip().lower()
        if self.dominio:
            self.dominio = self.dominio.strip().lower().rstrip(".")
            if validate_host(self.dominio, settings.HOSTS_DA_INSTALACAO):
                raise ValidationError({"dominio": _("Esse é um endereço da própria instalação.")})

    def save(self, *args, **kwargs):
        self.dominio = self.dominio.strip().lower().rstrip(".") if self.dominio else None
        super().save(*args, **kwargs)

    @classmethod
    def slug_livre(cls, nome):
        base = slugify(nome)[:50] or "organizacao"
        slug, n = base, 2
        while cls.objects.filter(slug=slug).exists():
            slug, n = f"{base}-{n}", n + 1
        return slug

    def proximo_numero_de_card(self):
        """Reserves the organization's next card number (the row lock prevents duplicate numbers)."""
        with transaction.atomic():
            travada = Organizacao.objects.select_for_update().get(pk=self.pk)
            travada.ultimo_numero_de_card += 1
            travada.save(update_fields=["ultimo_numero_de_card"])
        self.ultimo_numero_de_card = travada.ultimo_numero_de_card
        return travada.ultimo_numero_de_card


class Logo(models.Model):
    """The organization's logo, kept apart so the image only leaves the database when someone asks for it."""

    organizacao = models.OneToOneField(Organizacao, on_delete=models.CASCADE, primary_key=True, related_name="logo")
    conteudo = models.BinaryField()
    tipo = models.CharField(max_length=40)

    class Meta:
        verbose_name = _("logo")


class Membro(models.Model):
    class Papel(models.TextChoices):
        ADMIN = "admin", _("Administrador")
        MEMBRO = "membro", _("Membro")
        CONVIDADO = "convidado", _("Convidado")

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="membros")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="participacoes")
    papel = models.CharField(_("papel"), max_length=12, choices=Papel.choices, default=Papel.MEMBRO)
    entrou_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("membro")
        verbose_name_plural = _("membros")
        constraints = [
            models.UniqueConstraint(fields=["organizacao", "usuario"], name="membro_unico_por_organizacao"),
        ]

    def __str__(self):
        return _("%(pessoa)s em %(organizacao)s (%(papel)s)") % {
            "pessoa": self.usuario,
            "organizacao": self.organizacao,
            "papel": self.get_papel_display(),
        }

    @property
    def e_admin(self):
        return self.papel == self.Papel.ADMIN

    @property
    def pode_editar(self):
        return self.papel in (self.Papel.ADMIN, self.Papel.MEMBRO)
