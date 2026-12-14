import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


class CompromissoQuerySet(models.QuerySet):
    def visiveis_para(self, membro):
        """Events the member may see. Whoever created an event or takes part in it always sees it. Everyone else sees
        the events that are not private and whose card, when they have one, they see. Everything with
        "organizacao.ver_tudo", as with private tasks."""
        from trabalho.models import Card

        compromissos = self.filter(organizacao_id=membro.organizacao_id)
        if membro.pode("organizacao.ver_tudo"):
            return compromissos
        usuario_id = membro.usuario_id
        meus = Q(criado_por_id=usuario_id) | Q(pk__in=Compromisso.participantes.through.objects.filter(usuario_id=usuario_id).values("compromisso_id"))
        abertos = Q(privado=False) & (Q(card__isnull=True) | Q(card__in=Card.objects.visiveis_para(membro)))
        return compromissos.filter(meus | abertos)

    def entre(self, inicio, fim):
        """The events that happen, even in part, between these two moments."""
        return self.filter(inicio__lt=fim, fim__gt=inicio)


class Compromisso(models.Model):
    """Something with a date and time: a meeting, a shoot, a visit. It can belong to a card, have participants among
    the organization's members and be private to them. `fim` is exclusive: an all-day event ends at the midnight
    after its last day."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    titulo = models.CharField(_("título"), max_length=200)
    descricao = models.TextField(_("descrição"), blank=True)
    local = models.CharField(_("local"), max_length=200, blank=True)
    inicio = models.DateTimeField(_("início"))
    fim = models.DateTimeField(_("fim"))
    dia_inteiro = models.BooleanField(_("o dia todo"), default=False)
    card = models.ForeignKey(
        "trabalho.Card", verbose_name=_("card"), null=True, blank=True, on_delete=models.SET_NULL, related_name="compromissos"
    )
    participantes = models.ManyToManyField(
        settings.AUTH_USER_MODEL, verbose_name=_("participantes"), blank=True, related_name="+"
    )
    privado = models.BooleanField(_("privado"), default=False)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)

    objects = CompromissoQuerySet.as_manager()

    class Meta:
        ordering = ["inicio", "pk"]
        verbose_name = _("compromisso")
        indexes = [models.Index(fields=["organizacao", "inicio"])]
        constraints = [models.CheckConstraint(condition=Q(fim__gt=models.F("inicio")), name="compromisso_termina_depois")]

    def __str__(self):
        return self.titulo


def nova_chave():
    return secrets.token_urlsafe(24)


class Assinatura(models.Model):
    """A member's secret address for following the calendar in another app (Google Calendar, Outlook, a phone)."""

    membro = models.OneToOneField("organizacoes.Membro", on_delete=models.CASCADE, related_name="assinatura_da_agenda")
    chave = models.CharField(max_length=40, unique=True, default=nova_chave)
    criada_em = models.DateTimeField(auto_now_add=True)
