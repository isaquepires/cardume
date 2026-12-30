from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from organizacoes.models import Organizacao
from trabalho.models import Card, Coluna


class AutomacaoQuerySet(models.QuerySet):
    def visiveis_para(self, membro):
        """The automations of the flows the member can see."""
        from trabalho.models import Fluxo

        return self.filter(organizacao_id=membro.organizacao_id, coluna__fluxo__in=Fluxo.objects.visiveis_para(membro))


class Automacao(models.Model):
    """A rule attached to a column: when the trigger fires for a card, after the delay, if the conditions hold, it
    runs the actions, in a fixed order. `condicoes` and `acoes` keep ids (see forms.AutomacaoForm); an id whose
    object was deleted makes that step be skipped and noted in the run. `acoes["modulos"]` keeps, by module code, what
    the modules' own actions say (see modulos.automacao)."""

    class Gatilho(models.TextChoices):
        ENTROU = "entrou", _("Quando um card entra na coluna")
        SAIU = "saiu", _("Quando um card sai da coluna")
        TAREFAS_CONCLUIDAS = "tarefas_concluidas", _("Quando todas as tarefas de um card da coluna estão concluídas")
        TAREFA_CONCLUIDA = "tarefa_concluida", _("Quando uma tarefa de um card da coluna é concluída")

    class Contagem(models.TextChoices):
        """How the wait is counted: around the clock, or only in the organization's working hours or days."""

        CORRIDA = "corrida", _("Todas as horas")
        HORAS_UTEIS = "horas_uteis", _("Só o horário de trabalho")
        DIAS_UTEIS = "dias_uteis", _("Só os dias de trabalho")

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="automacoes")
    coluna = models.ForeignKey(Coluna, verbose_name=_("coluna"), on_delete=models.CASCADE, related_name="automacoes")
    nome = models.CharField(_("nome"), max_length=80)
    gatilho = models.CharField(_("quando"), max_length=20, choices=Gatilho.choices, default=Gatilho.ENTROU)
    atraso_em_minutos = models.PositiveIntegerField(_("esperar"), default=0)
    contagem = models.CharField(_("contagem da espera"), max_length=12, choices=Contagem.choices, default=Contagem.CORRIDA)
    condicoes = models.JSONField(default=dict, blank=True)
    acoes = models.JSONField(default=dict)
    ativa = models.BooleanField(_("ligada"), default=True)
    criada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    criada_em = models.DateTimeField(auto_now_add=True)
    alterada_em = models.DateTimeField(auto_now=True)

    objects = AutomacaoQuerySet.as_manager()

    class Meta:
        verbose_name = _("automação")
        verbose_name_plural = _("automações")
        ordering = ["coluna__ordem", "criada_em"]

    def __str__(self):
        return self.nome


class Execucao(models.Model):
    """A run of an automation for a card: scheduled when the trigger fires, carried out right away or, with a
    delay, by the worker. Kept for 90 days as the flow's automation history."""

    class Estado(models.TextChoices):
        AGENDADA = "agendada", _("Agendada")
        FEITA = "feita", _("Feita")
        PULADA = "pulada", _("Pulada")
        ERRO = "erro", _("Com erro")

    automacao = models.ForeignKey(Automacao, on_delete=models.CASCADE, related_name="execucoes")
    card = models.ForeignKey(Card, on_delete=models.CASCADE, related_name="+")
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.AGENDADA)
    executar_em = models.DateTimeField(default=timezone.now)
    # how many automations in a row led to this one, itself included: a chain keeps its count through the worker
    profundidade = models.PositiveSmallIntegerField(default=1)
    feita_em = models.DateTimeField(null=True, blank=True)
    # what the run did, or why it did nothing: codes with data (motor.NOTAS), shown in the reader's language
    notas = models.JSONField(default=list, blank=True)
    criada_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-criada_em", "-pk"]
        indexes = [models.Index(fields=["estado", "executar_em"], name="execucoes_a_fazer")]

    def __str__(self):
        return f"{self.automacao} · #{self.card.numero} · {self.get_estado_display()}"


class HorarioDeTrabalho(models.Model):
    """When the organization works: the days of the week (0 is Monday) and the hours, the same for all of them."""

    organizacao = models.OneToOneField(Organizacao, on_delete=models.CASCADE, related_name="+")
    dias = models.JSONField(default=list)
    inicio = models.TimeField(_("das"))
    fim = models.TimeField(_("às"))

    class Meta:
        verbose_name = _("horário de trabalho")

    def __str__(self):
        return f"{self.inicio:%H:%M}–{self.fim:%H:%M}"
