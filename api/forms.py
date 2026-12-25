from django import forms
from django.utils.translation import gettext_lazy as _


class ChaveForm(forms.Form):
    nome = forms.CharField(
        label=_("Nome"),
        max_length=80,
        help_text=_("Para lembrar onde a chave é usada, como “Planilha de vendas” ou “Integração com o ERP”."),
    )
    validade = forms.TypedChoiceField(
        label=_("Validade"),
        choices=[(30, _("30 dias")), (90, _("90 dias")), (365, _("1 ano")), (0, _("Sem prazo"))],
        coerce=int,
        initial=90,
    )
    somente_leitura = forms.BooleanField(
        label=_("Somente leitura"), required=False, help_text=_("A chave só consulta: não cria nem muda nada.")
    )
