from django import forms
from django.utils import timezone
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _

from trabalho.forms import CampoDeData

from .models import Recorrencia

Unidade = Recorrencia.Unidade

# the choices people get, as (unit, interval)
FREQUENCIAS = {
    "dia": (Unidade.DIA, 1),
    "semana": (Unidade.SEMANA, 1),
    "quinzena": (Unidade.SEMANA, 2),
    "mes": (Unidade.MES, 1),
    "trimestre": (Unidade.MES, 3),
    "semestre": (Unidade.MES, 6),
    "ano": (Unidade.ANO, 1),
}


class RecorrenciaForm(forms.Form):
    frequencia = forms.ChoiceField(label=_("Repetir"))
    termina_em = forms.DateField(
        label=_("Parar de repetir depois de"),
        required=False,
        widget=CampoDeData,
        help_text=_("Deixe vazio para repetir sem data para acabar."),
    )

    def __init__(self, *args, tarefa, regra=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.tarefa = tarefa
        self.fields["frequencia"].choices = [
            (chave, capfirst(Recorrencia(unidade=unidade, intervalo=intervalo).descricao()))
            for chave, (unidade, intervalo) in FREQUENCIAS.items()
        ]
        if regra is not None:
            atual = next(
                (chave for chave, par in FREQUENCIAS.items() if par == (regra.unidade, regra.intervalo)), "semana"
            )
            self.initial.setdefault("frequencia", atual)
            self.initial.setdefault("termina_em", regra.termina_em)
        else:
            self.initial.setdefault("frequencia", "semana")

    def clean_termina_em(self):
        termina_em = self.cleaned_data["termina_em"]
        comeco = self.tarefa.prazo or timezone.localdate()
        if termina_em is not None and termina_em <= comeco:
            raise forms.ValidationError(_("Escolha uma data depois do prazo desta tarefa."))
        return termina_em

    def regra(self):
        """The (unit, interval) chosen."""
        return FREQUENCIAS[self.cleaned_data["frequencia"]]
