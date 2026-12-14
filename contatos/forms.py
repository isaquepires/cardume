from django import forms
from django.utils.translation import gettext_lazy as _

from .models import Contato, GrupoDeContatos


class ContatoForm(forms.ModelForm):
    class Meta:
        model = Contato
        fields = ["tipo", "nome", "empresa", "cargo", "email", "telefone", "site", "observacoes", "grupos"]
        widgets = {"observacoes": forms.Textarea(attrs={"rows": 4}), "grupos": forms.CheckboxSelectMultiple}

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        empresas = Contato.objects.filter(organizacao=organizacao, tipo=Contato.Tipo.EMPRESA)
        if self.instance.pk:
            empresas = empresas.exclude(pk=self.instance.pk)
        self.fields["empresa"].queryset = empresas
        self.fields["empresa"].empty_label = _("Nenhuma")
        self.fields["grupos"].queryset = GrupoDeContatos.objects.filter(organizacao=organizacao)
        self.fields["empresa"].help_text = _("Só para pessoas: a empresa onde a pessoa trabalha, se for um contato.")

    def campos(self):
        dados = dict(self.cleaned_data)
        dados.pop("grupos")
        return dados


class ContatoRapidoForm(forms.Form):
    """A new contact made from a card: a name and, if known, an email."""

    nome = forms.CharField(label=_("Nome"), max_length=120)
    email = forms.EmailField(label=_("Email"), required=False)
