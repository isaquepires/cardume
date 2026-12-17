from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from . import servicos
from .models import MAXIMO_DE_MINUTOS


class TempoField(forms.Field):
    """Time as people write it ("1h30", "45min", "1,5"), cleaned to minutes."""

    widget = forms.TextInput

    def __init__(self, *args, maximo=MAXIMO_DE_MINUTOS, **kwargs):
        self.maximo = maximo
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        texto = (value or "").strip()
        if not texto:
            return None
        return servicos.ler_tempo(texto, maximo=self.maximo)

    def prepare_value(self, value):
        if isinstance(value, int):
            return formatar_para_editar(value)
        return value

    def widget_attrs(self, widget):
        atributos = super().widget_attrs(widget)
        atributos.update({"maxlength": "20", "autocomplete": "off", "size": "8"})
        return atributos


def formatar_para_editar(minutos):
    """Minutes as the form shows them back: "1h30", "2h", "45min"."""
    horas, resto = divmod(minutos, 60)
    if not horas:
        return f"{resto}min"
    return f"{horas}h{resto:02d}" if resto else f"{horas}h"


class RegistroForm(forms.Form):
    dia = forms.DateField(label=_("Dia"), widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    tempo = TempoField(label=_("Tempo"), help_text=_("Como 1h30, 45min ou 1,5."))
    descricao = forms.CharField(label=_("O que foi feito"), max_length=300, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and "dia" not in self.initial:
            self.initial["dia"] = timezone.localdate()
        self.fields["dia"].widget.attrs["max"] = timezone.localdate().isoformat()

    def clean_dia(self):
        dia = self.cleaned_data["dia"]
        if dia > timezone.localdate():
            raise forms.ValidationError(_("O dia não pode estar no futuro."))
        return dia


class PrevisaoForm(forms.Form):
    previstas = TempoField(
        label=_("Horas previstas"), required=False, maximo=servicos.MAXIMO_PREVISTO,
        help_text=_("Como 40h ou 12,5. Deixe vazio para tirar."),
    )


class CronometroForm(forms.Form):
    descricao = forms.CharField(label=_("O que vai fazer"), max_length=300, required=False)
