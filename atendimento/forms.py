from django import forms
from django.contrib.auth import get_user_model
from django.utils.translation import gettext_lazy as _

from trabalho.models import Coluna


class CaixaForm(forms.Form):
    coluna = forms.ModelChoiceField(
        label=_("Coluna dos cards novos"),
        queryset=Coluna.objects.none(),
        required=False,
        empty_label=_("Nenhuma (os e-mails novos esperam na caixa)"),
        help_text=_("Cada conversa nova vira um card aqui. As respostas vão para o card da conversa, onde ele estiver."),
    )
    lider = forms.ModelChoiceField(
        label=_("Líder dos cards novos"), queryset=get_user_model().objects.none(), required=False, empty_label=_("Ninguém")
    )
    ativa = forms.BooleanField(label=_("Receber e-mails"), required=False)

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["coluna"].queryset = (
            Coluna.objects.filter(fluxo__organizacao=organizacao, fluxo__arquivado=False)
            .select_related("fluxo")
            .order_by("fluxo__nome", "ordem")
        )
        self.fields["coluna"].label_from_instance = lambda coluna: f"{coluna.fluxo.nome}: {coluna.nome}"
        self.fields["lider"].queryset = get_user_model().objects.filter(participacoes__organizacao=organizacao).order_by(
            "nome", "email"
        )
