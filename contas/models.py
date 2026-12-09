from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone


class GerenteDeUsuarios(BaseUserManager):
    use_in_migrations = True

    def _criar(self, email, password, **campos):
        if not email:
            raise ValueError("O e-mail é obrigatório.")
        usuario = self.model(email=self.normalize_email(email).lower(), **campos)
        usuario.set_password(password)
        usuario.save(using=self._db)
        return usuario

    def create_user(self, email, password=None, **campos):
        campos.setdefault("is_staff", False)
        campos.setdefault("is_superuser", False)
        return self._criar(email, password, **campos)

    def create_superuser(self, email, password=None, **campos):
        campos["is_staff"] = True
        campos["is_superuser"] = True
        return self._criar(email, password, **campos)


class Usuario(AbstractBaseUser, PermissionsMixin):
    """A person who signs in to Cardume. Sign-in is by email, and the name is a single field."""

    email = models.EmailField("e-mail", unique=True)
    nome = models.CharField("nome", max_length=150, blank=True)
    is_staff = models.BooleanField("acessa o admin", default=False)
    is_active = models.BooleanField("ativo", default=True)
    date_joined = models.DateTimeField("cadastrado em", default=timezone.now)

    objects = GerenteDeUsuarios()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "usuário"
        verbose_name_plural = "usuários"
        ordering = ["nome", "email"]

    def __str__(self):
        return self.nome_de_exibicao

    @property
    def nome_de_exibicao(self):
        return self.nome or self.email.split("@")[0]

    @property
    def iniciais(self):
        partes = self.nome_de_exibicao.replace(".", " ").split()
        if len(partes) >= 2:
            return (partes[0][0] + partes[-1][0]).upper()
        return self.nome_de_exibicao[:2].upper()

    def get_full_name(self):
        return self.nome_de_exibicao

    def get_short_name(self):
        return self.nome_de_exibicao.split()[0]
