from django import forms
from django.utils.translation import gettext_lazy as _

from trabalho.forms import CampoDeData


class DatasForm(forms.Form):
    inicio = forms.DateField(label=_("Início"), required=False, widget=CampoDeData())
    prazo = forms.DateField(label=_("Prazo"), required=False, widget=CampoDeData())

    def clean(self):
        dados = super().clean()
        if dados.get("inicio") and dados.get("prazo") and dados["inicio"] > dados["prazo"]:
            self.add_error("inicio", _("O início precisa ser antes do prazo ou no mesmo dia."))
        return dados
