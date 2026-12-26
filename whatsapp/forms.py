from django import forms
from django.core.validators import RegexValidator
from django.utils.translation import gettext_lazy as _

from atendimento.forms import CaixaForm

so_numeros = RegexValidator(r"^[0-9]{5,40}$", _("Só números, como aparece na página do app na Meta."))


class ContaForm(forms.Form):
    """The number's connection. The token and the secret are never shown back: blank keeps the ones there are."""

    numero_id = forms.CharField(
        label=_("Identificação do número de telefone"),
        validators=[so_numeros],
        help_text=_("“Phone number ID” na página do app. Não é o número de telefone."),
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )
    conta_id = forms.CharField(
        label=_("Identificação da conta do WhatsApp Business"),
        validators=[so_numeros],
        help_text=_("“WhatsApp Business Account ID”, na mesma página."),
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )
    token = forms.CharField(
        label=_("Token de acesso"),
        max_length=2000,
        help_text=_("O de um usuário do sistema, feito no portfólio empresarial. O token de teste da página do app vale poucas horas."),
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
    )
    segredo = forms.CharField(
        label=_("Chave secreta do app"),
        max_length=200,
        help_text=_("Em Configurações do app, Básico. É ela que prova que os avisos vêm mesmo da Meta."),
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
    )

    def __init__(self, *args, conta, **kwargs):
        super().__init__(*args, **kwargs)
        if conta is not None:
            self.initial = {"numero_id": conta.numero_id, "conta_id": conta.conta_id, **self.initial}
            for nome in ("token", "segredo"):
                self.fields[nome].required = False
                self.fields[nome].widget.attrs["placeholder"] = _("Guardado. Preencha só para trocar.")

    def clean_token(self):
        # copied from a page, it may bring a line break along
        return "".join(self.cleaned_data["token"].split())

    def clean_segredo(self):
        return "".join(self.cleaned_data["segredo"].split())


class DestinoForm(CaixaForm):
    """Where new conversations become cards; empty, they follow the service inbox."""

    ativa = None
    pais = forms.RegexField(
        label=_("Código do país"),
        regex=r"^[1-9][0-9]{0,3}$",
        help_text=_("Vale para os telefones anotados sem ele. O do Brasil é 55."),
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
    )

    def __init__(self, *args, organizacao, caixa, **kwargs):
        super().__init__(*args, organizacao=organizacao, **kwargs)
        coluna, lider = self.fields["coluna"], self.fields["lider"]
        coluna.help_text = _("Cada conversa nova vira um card aqui.")
        coluna.empty_label = (
            _("A da caixa de atendimento (%(coluna)s)") % {"coluna": f"{caixa.coluna.fluxo.nome}: {caixa.coluna.nome}"}
            if caixa is not None and caixa.coluna
            else _("Nenhuma (as conversas novas esperam)")
        )
        lider.empty_label = (
            _("Quem lidera os da caixa de atendimento (%(pessoa)s)") % {"pessoa": caixa.lider.nome_de_exibicao}
            if caixa is not None and caixa.lider
            else _("Ninguém")
        )


class TextoForm(forms.Form):
    texto = forms.CharField(label=_("Mensagem"), max_length=4096, widget=forms.Textarea(attrs={"rows": 4}))


class ModeloForm(forms.Form):
    """The values of a template's variables."""

    def __init__(self, *args, modelo, **kwargs):
        super().__init__(*args, **kwargs)
        self.modelo = modelo
        for nome in modelo["variaveis"]:
            self.fields[f"var_{nome}"] = forms.CharField(
                label=_("Campo %(nome)s") % {"nome": "{{" + nome + "}}"}, max_length=500
            )

    @property
    def valores(self):
        return {nome: self.cleaned_data[f"var_{nome}"] for nome in self.modelo["variaveis"]}
