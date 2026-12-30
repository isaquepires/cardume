from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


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

    # the colors of static/cardume/cardume.css (.cor-azul...) the people take turns with
    CORES = ("azul", "verde", "laranja", "roxo", "rosa", "vermelho", "cinza")

    email = models.EmailField(_("e-mail"), unique=True)
    nome = models.CharField(_("nome"), max_length=150, blank=True)
    is_staff = models.BooleanField(_("acessa o admin"), default=False)
    is_active = models.BooleanField(_("ativo"), default=True)
    date_joined = models.DateTimeField(_("cadastrado em"), default=timezone.now)
    # the language the person last used the site in, for what is sent to them later (emails from the worker)
    idioma = models.CharField(_("idioma"), max_length=10, blank=True)

    objects = GerenteDeUsuarios()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = _("usuário")
        verbose_name_plural = _("usuários")
        ordering = ["nome", "email"]

    def __str__(self):
        return self.nome_de_exibicao

    @property
    def email_confirmado(self):
        """Whether the person proved the account's email is theirs. Until then anyone may have opened the account with
        it, so what is meant for the address (an invitation) must not go to the account."""
        return self.emailaddress_set.filter(email__iexact=self.email, verified=True).exists()

    def tirar_outros_enderecos(self):
        """For when the owner of the account's email shows up: addresses left there before may be someone else's, and
        any of them would get a link to a new password."""
        self.emailaddress_set.exclude(email__iexact=self.email).delete()

    @property
    def nome_de_exibicao(self):
        return self.nome or self.email.split("@")[0]

    @property
    def cor(self):
        """The color behind the initials: always the same one for the person, so faces on a board are told apart."""
        return self.CORES[(self.pk or 0) % len(self.CORES)]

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
