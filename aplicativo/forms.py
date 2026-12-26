from django import forms
from django.utils.translation import gettext_lazy as _

from . import icones


class AplicativoForm(forms.Form):
    nome_curto = forms.CharField(
        label=_("Nome que aparece embaixo do ícone"),
        max_length=30,
        required=False,
        help_text=_("Os celulares cortam nomes com mais de umas 12 letras. Vazio, é o nome da organização."),
    )
    icone = forms.FileField(
        label=_("Ícone"),
        required=False,
        widget=forms.FileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
        help_text=_(
            "Uma imagem quadrada, em PNG, JPEG ou WebP, de preferência com 512 pixels de lado. Sem ela, o ícone é o "
            "logo da organização, se ele for quase quadrado, ou as iniciais do nome."
        ),
    )
    remover_icone = forms.BooleanField(label=_("Remover o ícone enviado"), required=False)

    def __init__(self, *args, aplicativo, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["nome_curto"].initial = aplicativo.nome_curto
        if not aplicativo.icone:
            del self.fields["remover_icone"]

    def clean_nome_curto(self):
        return " ".join(self.cleaned_data["nome_curto"].split())

    def clean_icone(self):
        arquivo = self.cleaned_data["icone"]
        return icones.preparar(arquivo) if arquivo else None
