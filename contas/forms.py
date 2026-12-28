from allauth.core import context
from django import forms
from django.conf import settings
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _


class CadastroForm(forms.Form):
    """Extra fields on the django-allauth sign-up form."""

    nome = forms.CharField(label=_("Seu nome"), max_length=150)

    def clean(self):
        dados = super().clean()
        if not settings.CADASTRO_ABERTO:
            # allauth imports this module while it builds its own forms, too early for the models the adapter needs
            from .adaptador import convite_do_pedido

            convite = convite_do_pedido(context.request)
            email = self.cleaned_data.get("email")
            if email and (convite is None or email.lower() != convite.email):
                self.add_error("email", gettext("Crie a conta com o e-mail que recebeu o convite."))
        return dados

    def signup(self, request, user):
        user.nome = self.cleaned_data["nome"].strip()
        user.save(update_fields=["nome"])
