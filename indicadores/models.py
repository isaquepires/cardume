from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils.translation import gettext_lazy as _

from trabalho import status as situacao

# indicators in one dashboard
MAXIMO_DE_INDICADORES = 24


class Painel(models.Model):
    """A dashboard: indicators side by side, shared with the organization or seen only by its owner (`dono`)."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    nome = models.CharField(_("nome"), max_length=80)
    # set on a dashboard only its owner sees, which goes away with the owner's account
    dono = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome", "pk"]
        verbose_name = _("painel de indicadores")

    def __str__(self):
        return self.nome

    @property
    def compartilhado(self):
        return self.dono_id is None


class Indicador(models.Model):
    """One number, chart or list in a dashboard, computed when someone opens it over the cards they may see."""

    class Tipo(models.TextChoices):
        NUMERO = "numero", _("Número de cards")
        AGRUPADO = "agrupado", _("Cards agrupados")
        VAZAO = "vazao", _("Cards terminados por semana")
        LEAD_TIME = "lead_time", _("Lead time")
        LISTA = "lista", _("Lista de cards")

    class Agrupar(models.TextChoices):
        COLUNA = "coluna", _("Coluna")
        LIDER = "lider", _("Líder")
        TAG = "tag", _("Tag")
        STATUS = "status", _("Status")
        FLUXO = "fluxo", _("Fluxo")

    class Lider(models.TextChoices):
        QUALQUER = "", _("Qualquer líder")
        EU = "eu", _("Liderados por quem está vendo")
        SEM = "sem", _("Sem líder")

    class Prazo(models.TextChoices):
        QUALQUER = "", _("Qualquer prazo")
        ATRASADOS = "atrasados", _("Atrasados")
        SEMANA = "semana", _("Vencem nos próximos 7 dias")
        SEM = "sem", _("Sem prazo")

    class Largura(models.TextChoices):
        TERCO = "terco", _("Um terço da linha")
        METADE = "metade", _("Metade da linha")
        INTEIRA = "inteira", _("A linha inteira")

    painel = models.ForeignKey(Painel, on_delete=models.CASCADE, related_name="indicadores")
    tipo = models.CharField(_("tipo"), max_length=12, choices=Tipo)
    titulo = models.CharField(_("título"), max_length=80)
    # a flow or a tag deleted later leaves its name, so the indicator says what it lost instead of counting everything
    fluxo = models.ForeignKey("trabalho.Fluxo", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    fluxo_nome = models.CharField(max_length=120, blank=True)
    tag = models.ForeignKey("trabalho.Tag", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    tag_nome = models.CharField(max_length=60, blank=True)
    status = models.CharField(
        _("status"), max_length=12, blank=True, default=situacao.EM_ABERTO,
        choices=[("", _("Qualquer status")), *situacao.PARA_PROCURAR],
    )
    lider = models.CharField(_("líder"), max_length=3, blank=True, choices=Lider)
    prazo = models.CharField(_("prazo"), max_length=10, blank=True, choices=Prazo)
    agrupar_por = models.CharField(_("agrupar por"), max_length=8, blank=True, choices=Agrupar)
    semanas = models.PositiveSmallIntegerField(
        _("semanas"), default=12, validators=[MinValueValidator(2), MaxValueValidator(26)]
    )
    largura = models.CharField(_("largura"), max_length=8, choices=Largura, default=Largura.TERCO)
    ordem = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["ordem", "pk"]
        verbose_name = _("indicador")

    def __str__(self):
        return self.titulo

    @property
    def pede_fluxo(self):
        """Whether the indicator only makes sense in one flow."""
        return self.tipo in (self.Tipo.VAZAO, self.Tipo.LEAD_TIME) or (
            self.tipo == self.Tipo.AGRUPADO and self.agrupar_por == self.Agrupar.COLUNA
        )

    @property
    def por_periodo(self):
        """Whether it counts what finished in its last weeks, where the status and the due date do not apply."""
        return self.tipo in (self.Tipo.VAZAO, self.Tipo.LEAD_TIME)
