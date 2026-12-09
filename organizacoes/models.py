from django.conf import settings
from django.db import models, transaction
from django.utils.text import slugify


class Organizacao(models.Model):
    """O espaço de trabalho de uma empresa ou equipe. Todo dado do domínio pertence a uma organização."""

    nome = models.CharField(max_length=120)
    slug = models.SlugField("endereço", max_length=60, unique=True)
    ultimo_numero_de_card = models.PositiveIntegerField(default=0, editable=False)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "organização"
        verbose_name_plural = "organizações"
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
        """Reserva o próximo número de card da organização (a trava da linha evita números repetidos)."""
        with transaction.atomic():
            travada = Organizacao.objects.select_for_update().get(pk=self.pk)
            travada.ultimo_numero_de_card += 1
            travada.save(update_fields=["ultimo_numero_de_card"])
        self.ultimo_numero_de_card = travada.ultimo_numero_de_card
        return travada.ultimo_numero_de_card


class Membro(models.Model):
    class Papel(models.TextChoices):
        ADMIN = "admin", "Administrador"
        MEMBRO = "membro", "Membro"
        CONVIDADO = "convidado", "Convidado"

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="membros")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="participacoes")
    papel = models.CharField(max_length=12, choices=Papel.choices, default=Papel.MEMBRO)
    entrou_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "membro"
        verbose_name_plural = "membros"
        constraints = [
            models.UniqueConstraint(fields=["organizacao", "usuario"], name="membro_unico_por_organizacao"),
        ]

    def __str__(self):
        return f"{self.usuario} em {self.organizacao} ({self.get_papel_display()})"

    @property
    def e_admin(self):
        return self.papel == self.Papel.ADMIN

    @property
    def pode_editar(self):
        return self.papel in (self.Papel.ADMIN, self.Papel.MEMBRO)
