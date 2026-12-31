import secrets

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.functions import Lower
from django.http.request import validate_host
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from . import permissoes
from .marca import validar_cor, validar_dominio
from .recursos import CODIGOS as CODIGOS_DOS_RECURSOS


class Plano(models.Model):
    """The modules an organization may use, set by whoever runs the installation, so it can offer plans. The
    organization's admins then turn on or off only those (see docs/ARCHITECTURE.md, "Modules")."""

    nome = models.CharField(_("nome"), max_length=60, unique=True)
    modulos = models.JSONField(_("módulos"), default=list, blank=True)
    cota_de_arquivos_mb = models.PositiveIntegerField(
        _("cota de arquivos (MB)"),
        null=True,
        blank=True,
        help_text=_("Espaço para arquivos de cada organização do plano. Vazio: o da instalação (ARQUIVOS_COTA_MB)."),
    )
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
    # codes of the core features the organization turned off (see organizacoes/recursos.py)
    recursos_desligados = models.JSONField(default=list, blank=True, editable=False)
    # the organization's own words for "card" and "flow", by language (see organizacoes/vocabulario.py)
    vocabulario = models.JSONField(default=dict, blank=True, editable=False)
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

    @property
    def recursos(self):
        """{feature code: whether it is on}, for code and templates (`organizacao.recursos.lista`)."""
        return {codigo: codigo not in (self.recursos_desligados or []) for codigo in CODIGOS_DOS_RECURSOS}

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
        return self.reservar_numeros_de_card(1)[0]

    def reservar_numeros_de_card(self, quantos):
        """Reserves the next `quantos` card numbers, in order."""
        with transaction.atomic():
            travada = Organizacao.objects.select_for_update().get(pk=self.pk)
            primeiro = travada.ultimo_numero_de_card + 1
            travada.ultimo_numero_de_card += quantos
            travada.save(update_fields=["ultimo_numero_de_card"])
        self.ultimo_numero_de_card = travada.ultimo_numero_de_card
        return range(primeiro, primeiro + quantos)


class Logo(models.Model):
    """The organization's logo, kept apart so the image only leaves the database when someone asks for it."""

    organizacao = models.OneToOneField(Organizacao, on_delete=models.CASCADE, primary_key=True, related_name="logo")
    conteudo = models.BinaryField()
    tipo = models.CharField(max_length=40)

    class Meta:
        verbose_name = _("logo")


class Perfil(models.Model):
    """A custom access profile: a named set of permissions (organizacoes.permissoes) the admins give to members."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="perfis")
    nome = models.CharField(_("nome"), max_length=60)
    permissoes = models.JSONField(_("permissões"), default=list, blank=True)

    class Meta:
        verbose_name = _("perfil de acesso")
        verbose_name_plural = _("perfis de acesso")
        ordering = ["nome"]
        constraints = [
            models.UniqueConstraint(fields=["organizacao", "nome"], name="perfil_unico_por_organizacao"),
        ]

    def __str__(self):
        return self.nome


class Membro(models.Model):
    class Papel(models.TextChoices):
        ADMIN = "admin", _("Administrador")
        MEMBRO = "membro", _("Membro")
        CONVIDADO = "convidado", _("Convidado")
        PERSONALIZADO = "perfil", _("Perfil personalizado")

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="membros")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="participacoes")
    papel = models.CharField(_("papel"), max_length=12, choices=Papel.choices, default=Papel.MEMBRO)
    # with papel "perfil", the custom profile whose permissions the member has. RESTRICT: a profile in use cannot be
    # deleted on its own, but goes away with the whole organization
    perfil = models.ForeignKey(
        Perfil, verbose_name=_("perfil"), null=True, blank=True, on_delete=models.RESTRICT, related_name="membros"
    )
    entrou_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("membro")
        verbose_name_plural = _("membros")
        constraints = [
            models.UniqueConstraint(fields=["organizacao", "usuario"], name="membro_unico_por_organizacao"),
            models.CheckConstraint(
                condition=models.Q(papel="perfil", perfil__isnull=False)
                | (~models.Q(papel="perfil") & models.Q(perfil__isnull=True)),
                name="perfil_so_com_papel_personalizado",
                violation_error_message=_("Escolha o perfil personalizado, e só com o papel Perfil personalizado."),
            ),
        ]

    def __str__(self):
        return _("%(pessoa)s em %(organizacao)s (%(papel)s)") % {
            "pessoa": self.usuario,
            "organizacao": self.organizacao,
            "papel": self.acesso,
        }

    def clean(self):
        if self.perfil_id and self.perfil.organizacao_id != self.organizacao_id:
            raise ValidationError({"perfil": _("Esse perfil é de outra organização.")})

    @property
    def acesso(self):
        """The name of the member's profile: a custom one's, or the built-in role's."""
        return self.perfil.nome if self.perfil_id else self.get_papel_display()

    @property
    def valor_do_acesso(self):
        """How the member's profile is written in the forms: a role, or "perfil:<id>"."""
        return f"perfil:{self.perfil_id}" if self.perfil_id else self.papel

    @property
    def e_admin(self):
        return self.papel == self.Papel.ADMIN

    @cached_property
    def permissoes(self):
        """The codes of what the member may do (admins: everything the installation has)."""
        if self.perfil_id:
            return frozenset(self.perfil.permissoes)
        return frozenset(permissoes.do_papel(self.papel))

    def pode(self, codigo):
        return codigo in self.permissoes

    @cached_property
    def permite(self):
        """The permissions as nested dicts, for templates: `{% if membro.permite.cards.editar %}`."""
        arvore = {}
        for codigo in self.permissoes:
            area, _ponto, acao = codigo.partition(".")
            arvore.setdefault(area, {})[acao] = True
        return arvore



def _chave_do_convite():
    return secrets.token_urlsafe(24)


class ConviteQuerySet(models.QuerySet):
    def pendentes(self):
        return self.filter(expira_em__gt=timezone.now())


class Convite(models.Model):
    """An invitation, sent by email, for someone without an account to join the organization. The link carries a
    random key; whoever signs in with the invited email accepts it and becomes a member with the profile it names."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="convites")
    # kept in lowercase, as typed but for case
    email = models.EmailField(_("e-mail"))
    papel = models.CharField(_("papel"), max_length=12, choices=Membro.Papel.choices, default=Membro.Papel.MEMBRO)
    # a custom profile deleted after the invitation was sent turns it into a member's
    perfil = models.ForeignKey(Perfil, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    chave = models.CharField(max_length=40, unique=True, default=_chave_do_convite, editable=False)
    convidado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    expira_em = models.DateTimeField()

    objects = ConviteQuerySet.as_manager()

    class Meta:
        verbose_name = _("convite")
        constraints = [models.UniqueConstraint(fields=["organizacao", "email"], name="um_convite_por_email")]

    def __str__(self):
        return self.email

    @property
    def acesso(self):
        if self.papel == Membro.Papel.PERSONALIZADO and self.perfil_id:
            return self.perfil.nome
        if self.papel == Membro.Papel.PERSONALIZADO:
            return Membro.Papel.MEMBRO.label
        return self.get_papel_display()

    @property
    def vencido(self):
        return self.expira_em <= timezone.now()

class Equipe(models.Model):
    """A group of the organization's people with a name (Design, Support). A flow opens to all of them at once
    (`Fluxo.equipes`) and follows who comes in or leaves; they can join a card together and be called by the team's
    name in a comment. What each one may do is still up to their profile."""

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="equipes")
    nome = models.CharField(_("nome"), max_length=60)
    pessoas = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="equipes", verbose_name=_("pessoas da equipe")
    )

    class Meta:
        verbose_name = _("equipe")
        verbose_name_plural = _("equipes")
        ordering = ["nome"]
        constraints = [models.UniqueConstraint("organizacao", Lower("nome"), name="equipe_unica_por_organizacao")]

    def __str__(self):
        return self.nome


class RegistroDeAuditoria(models.Model):
    """One line of the organization's audit log: who did what to its people, profiles, settings and flows, and when.
    People are kept as references, not names, so their names leave the log with their accounts (organizacoes.auditoria
    writes and reads it)."""

    class Acao(models.TextChoices):
        ORGANIZACAO_CRIADA = "organizacao_criada", _("Organização criada")
        MEMBRO_ADICIONADO = "membro_adicionado", _("Pessoa adicionada")
        MEMBRO_REMOVIDO = "membro_removido", _("Pessoa tirada da organização")
        ACESSO_ALTERADO = "acesso_alterado", _("Perfil de uma pessoa mudado")
        PERFIL_CRIADO = "perfil_criado", _("Perfil criado")
        PERFIL_ALTERADO = "perfil_alterado", _("Perfil alterado")
        PERFIL_APAGADO = "perfil_apagado", _("Perfil apagado")
        MARCA_ALTERADA = "marca_alterada", _("Marca alterada")
        MODULOS_ALTERADOS = "modulos_alterados", _("Módulos ligados ou desligados")
        RECURSOS_ALTERADOS = "recursos_alterados", _("Recursos do núcleo ligados ou desligados")
        VOCABULARIO_ALTERADO = "vocabulario_alterado", _("Vocabulário alterado")
        FLUXO_CRIADO = "fluxo_criado", _("Fluxo criado")
        FLUXO_CONFIGURADO = "fluxo_configurado", _("Fluxo configurado")
        CARD_APAGADO = "card_apagado", _("Card apagado")
        TAG_APAGADA = "tag_apagada", _("Tag apagada")
        CONVITE_ENVIADO = "convite_enviado", _("Convite enviado")
        CONVITE_CANCELADO = "convite_cancelado", _("Convite cancelado")
        CONTA_APAGADA = "conta_apagada", _("Conta apagada")
        EQUIPE_CRIADA = "equipe_criada", _("Equipe criada")
        EQUIPE_RENOMEADA = "equipe_renomeada", _("Equipe renomeada")
        EQUIPE_APAGADA = "equipe_apagada", _("Equipe apagada")
        ENTROU_NA_EQUIPE = "entrou_na_equipe", _("Pessoa posta em uma equipe")
        SAIU_DA_EQUIPE = "saiu_da_equipe", _("Pessoa tirada de uma equipe")

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="auditoria")
    quando = models.DateTimeField(_("quando"), default=timezone.now)
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("quem"), null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    acao = models.CharField(_("ação"), max_length=30, choices=Acao.choices)
    # the person the action was about (added, removed, given another profile)
    pessoa = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    dados = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = _("registro de auditoria")
        verbose_name_plural = _("registros de auditoria")
        ordering = ["-quando", "-pk"]
        indexes = [models.Index(fields=["organizacao", "-quando"], name="auditoria_por_organizacao")]

    def __str__(self):
        return f"{self.organizacao} · {self.get_acao_display()} · {self.quando:%Y-%m-%d %H:%M}"
