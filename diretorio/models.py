import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from organizacoes import permissoes
from organizacoes.models import Membro, Organizacao, Perfil


class Diretorio(models.Model):
    """The organization's connection to its company's directory: the key the directory uses, and the profile of who it
    brings in. Only a hash of the key is stored; the key itself is shown once, when it is made."""

    organizacao = models.OneToOneField(Organizacao, on_delete=models.CASCADE, related_name="diretorio")
    prefixo = models.CharField(max_length=16)
    hash = models.CharField(max_length=64, unique=True)
    chave_criada_em = models.DateTimeField()
    chave_criada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    usado_em = models.DateTimeField(null=True, blank=True)
    papel = models.CharField(_("papel"), max_length=12, choices=Membro.Papel.choices, default=Membro.Papel.MEMBRO)
    perfil = models.ForeignKey(Perfil, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        verbose_name = _("diretório da empresa")
        verbose_name_plural = _("diretórios das empresas")

    def __str__(self):
        return str(self.organizacao)

    @property
    def valor_do_acesso(self):
        """The profile for who comes in, as organizacoes.servicos reads it. A custom one that was deleted turns into a
        guest's, the one that sees the least."""
        if self.papel == Membro.Papel.PERSONALIZADO:
            return f"perfil:{self.perfil_id}" if self.perfil_id else Membro.Papel.CONVIDADO.value
        return self.papel


class Pessoa(models.Model):
    """What the directory says about someone. Whether they are active there is not kept here: being a member of the
    organization is what says it. The row stays when the directory deactivates the person, because it still asks about
    them; it goes away when the directory deletes them."""

    diretorio = models.ForeignKey(Diretorio, on_delete=models.CASCADE, related_name="pessoas")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    nome_de_usuario = models.CharField(max_length=255)
    id_externo = models.CharField(max_length=255, blank=True)
    email = models.EmailField()
    # the name the directory last gave, to tell it from one the person chose for themselves
    nome = models.CharField(max_length=150, blank=True)
    # the attributes as they came, to be given back the same (diretorio/protocolo.py says which ones are kept)
    dados = models.JSONField(default=dict)
    # the current profile came from a group, so it goes away with it
    acesso_pelo_grupo = models.BooleanField(default=False)
    criada_em = models.DateTimeField(auto_now_add=True)
    alterada_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("pessoa do diretório")
        verbose_name_plural = _("pessoas do diretório")
        constraints = [
            models.UniqueConstraint(fields=["diretorio", "usuario"], name="diretorio_pessoa_unica"),
            models.UniqueConstraint("diretorio", Lower("nome_de_usuario"), name="diretorio_nome_de_usuario_unico"),
        ]
        indexes = [models.Index(fields=["diretorio", "id_externo"])]

    def __str__(self):
        return self.nome_de_usuario


class Grupo(models.Model):
    """A group of the directory. An admin may give a profile to whoever is in it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    diretorio = models.ForeignKey(Diretorio, on_delete=models.CASCADE, related_name="grupos")
    nome = models.CharField(_("nome"), max_length=255)
    id_externo = models.CharField(max_length=255, blank=True)
    papel = models.CharField(_("papel"), max_length=12, choices=Membro.Papel.choices, blank=True)
    perfil = models.ForeignKey(Perfil, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    pessoas = models.ManyToManyField(Pessoa, blank=True, related_name="grupos")
    criado_em = models.DateTimeField(auto_now_add=True)
    alterado_em = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nome", "pk"]
        verbose_name = _("grupo do diretório")
        verbose_name_plural = _("grupos do diretório")
        constraints = [models.UniqueConstraint("diretorio", Lower("nome"), name="diretorio_grupo_unico")]

    def __str__(self):
        return self.nome

    @property
    def valor_do_acesso(self):
        """The profile the group gives, or "" when it gives none."""
        if self.papel == Membro.Papel.PERSONALIZADO:
            return f"perfil:{self.perfil_id}" if self.perfil_id else ""
        return self.papel

    @property
    def permissoes(self):
        """What the group's profile allows."""
        return frozenset(self.perfil.permissoes if self.perfil_id else permissoes.do_papel(self.papel))
