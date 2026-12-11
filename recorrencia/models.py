from calendar import monthrange
from datetime import date, timedelta

from django.db import models
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext


class Recorrencia(models.Model):
    """How a task repeats. The rule sits on the task's open occurrence: when that one is completed, the module creates
    the next occurrence and moves the rule to it, remembering the one it came from (`anterior`).

    The series counts from `inicio` (the due date of the task the rule was set on, or the day it was set), so a task
    due on the 31st every month stays on the last day of shorter months and comes back to the 31st."""

    class Unidade(models.TextChoices):
        DIA = "dia", _("dia")
        SEMANA = "semana", _("semana")
        MES = "mes", _("mês")
        ANO = "ano", _("ano")

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    tarefa = models.OneToOneField("trabalho.Tarefa", on_delete=models.CASCADE, related_name="recorrencia")
    anterior = models.ForeignKey(
        "trabalho.Tarefa", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    unidade = models.CharField(max_length=6, choices=Unidade.choices)
    intervalo = models.PositiveSmallIntegerField(default=1)
    inicio = models.DateField()
    termina_em = models.DateField(_("parar de repetir depois de"), null=True, blank=True)
    alterada_em = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.tarefa}: {self.descricao()}"

    def descricao(self):
        """How often, in words: "toda semana", "a cada 3 meses"."""
        n = self.intervalo
        if n == 1:
            return str(
                {
                    self.Unidade.DIA: _("todo dia"),
                    self.Unidade.SEMANA: _("toda semana"),
                    self.Unidade.MES: _("todo mês"),
                    self.Unidade.ANO: _("todo ano"),
                }[self.unidade]
            )
        if self.unidade == self.Unidade.DIA:
            return ngettext("a cada %(n)s dia", "a cada %(n)s dias", n) % {"n": n}
        if self.unidade == self.Unidade.SEMANA:
            return ngettext("a cada %(n)s semana", "a cada %(n)s semanas", n) % {"n": n}
        if self.unidade == self.Unidade.MES:
            return ngettext("a cada %(n)s mês", "a cada %(n)s meses", n) % {"n": n}
        return ngettext("a cada %(n)s ano", "a cada %(n)s anos", n) % {"n": n}

    def data(self, k):
        """The k-th date of the series after `inicio`."""
        passos = self.intervalo * k
        if self.unidade == self.Unidade.DIA:
            return self.inicio + timedelta(days=passos)
        if self.unidade == self.Unidade.SEMANA:
            return self.inicio + timedelta(weeks=passos)
        meses = passos * (12 if self.unidade == self.Unidade.ANO else 1)
        indice = self.inicio.month - 1 + meses
        ano, mes = self.inicio.year + indice // 12, indice % 12 + 1
        return date(ano, mes, min(self.inicio.day, monthrange(ano, mes)[1]))

    def proxima(self, depois_de, hoje):
        """The first date of the series after `depois_de` and not before `hoje`."""
        limite = max(depois_de + timedelta(days=1), hoje)
        # start from a guess that never overshoots (the longest step), instead of walking the whole series
        maior_passo = {self.Unidade.DIA: 1, self.Unidade.SEMANA: 7, self.Unidade.MES: 31, self.Unidade.ANO: 366}
        k = max(1, (limite - self.inicio).days // (maior_passo[self.unidade] * self.intervalo))
        while self.data(k) < limite:
            k += 1
        return self.data(k)
