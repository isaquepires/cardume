from django.conf import settings
from django.db import models, transaction
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _


class Organizacao(models.Model):
    """The workspace of a company or team. All domain data belongs to an organization."""

    nome = models.CharField(_("nome"), max_length=120)
    slug = models.SlugField(_("endereço"), max_length=60, unique=True)
    ultimo_numero_de_card = models.PositiveIntegerField(default=0, editable=False)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("organização")
        verbose_name_plural = _("organizações")
        ordering = ["nome"]

    def __str__(self):
        return self.nome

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
