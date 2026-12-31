from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Modelo(models.Model):
    """A flow template an organization saved from one of its flows: the columns, each with its type, WIP limit and
    expected hours, the description and the modules' setup of the flow (custom fields, automations, color signal
    limits). Cards and members are not part of it."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    nome = models.CharField(_("nome"), max_length=120)
    descricao = models.TextField(_("descrição"), blank=True)
    # [{"nome", "tipo", "limite_wip", "tempo_estimado_horas", "sem_entrada_a_mao", "instrucoes"}], in order, as trabalho.servicos.criar_fluxo takes them
    colunas = models.JSONField(default=list)
    # {module code: its setup of the flow}, as modulos.registro.exportar_fluxo gives it (custom fields, automations...)
    modulos = models.JSONField(default=dict, blank=True)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome", "pk"]
        verbose_name = _("modelo de fluxo")

    def __str__(self):
        return self.nome


class GrupoPronto(models.Model):
    """A group of tasks an organization uses again and again (a briefing's, a delivery's), to put on a card at once, by
    hand or by an automation."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    nome = models.CharField(_("nome"), max_length=80)
    # [{"titulo", "do_lider", "prazo_em_dias", "marco"}], in order (see grupos.conferir)
    tarefas = models.JSONField(default=list)
    criado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome", "pk"]
        verbose_name = _("grupo de tarefas pronto")
        constraints = [models.UniqueConstraint(fields=["organizacao", "nome"], name="um_grupo_pronto_por_nome")]

    def __str__(self):
        return self.nome
