from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Configuracao


class ConfiguracaoForm(forms.ModelForm):
    class Meta:
        model = Configuracao
        fields = ["dias_antes_do_prazo", "dias_parado_amarelo", "dias_parado_vermelho", "coluna_vermelho"]
        widgets = {"coluna_vermelho": forms.Select}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["coluna_vermelho"].choices = [("", _("Nunca")), *Configuracao.Vezes.choices]

    def clean(self):
        dados = super().clean()
        amarelo, vermelho = dados.get("dias_parado_amarelo"), dados.get("dias_parado_vermelho")
        if amarelo is not None and vermelho is not None and vermelho <= amarelo:
            self.add_error("dias_parado_vermelho", _("O vermelho precisa vir depois do amarelo."))
        return dados
