from django import forms
from django.utils.translation import gettext_lazy as _


class CadastroForm(forms.Form):
    """Extra fields on the django-allauth sign-up form."""

    nome = forms.CharField(label=_("Seu nome"), max_length=150)

    def signup(self, request, user):
        user.nome = self.cleaned_data["nome"].strip()
        user.save(update_fields=["nome"])
