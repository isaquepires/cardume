from django import forms


class CadastroForm(forms.Form):
    """Campos a mais no cadastro do django-allauth."""

    nome = forms.CharField(label="Seu nome", max_length=150)

    def signup(self, request, user):
        user.nome = self.cleaned_data["nome"].strip()
        user.save(update_fields=["nome"])
