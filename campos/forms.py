from django import forms
from django.utils import formats
from django.utils.translation import gettext_lazy as _

from trabalho.forms import CampoDeData, pessoas_da_organizacao

from .models import Campo, Opcao


class CampoForm(forms.ModelForm):
    class Meta:
        model = Campo
        fields = ["nome", "tipo", "no_quadro", "ordem"]

    def __init__(self, *args, fluxo, **kwargs):
        super().__init__(*args, **kwargs)
        self.fluxo = fluxo
        self.instance.fluxo = fluxo
        self.instance.organizacao_id = fluxo.organizacao_id
        if self.instance.pk is None and not self.is_bound:
            self.initial["ordem"] = fluxo.campos.count() + 1

    def clean_nome(self):
        nome = self.cleaned_data["nome"].strip()
        repetidos = self.fluxo.campos.filter(nome__iexact=nome).exclude(pk=self.instance.pk)
        if repetidos.exists():
            raise forms.ValidationError(_("Este fluxo já tem um campo com esse nome."))
        return nome

    def clean_tipo(self):
        tipo = self.cleaned_data["tipo"]
        mudou = self.instance.pk is not None and tipo != self.instance.tipo
        if mudou and self.instance.valores.exists():
            raise forms.ValidationError(
                _("Este campo já tem valores nos cards. Para usar outro tipo, crie um campo novo.")
            )
        return tipo


class OpcoesBaseFormSet(forms.BaseInlineFormSet):
    """The choices of a list field. `exigir` says whether the field's type takes them."""

    exigir = True

    def clean(self):
        super().clean()
        if not self.exigir:
            return
        nomes = []
        for form in self.forms:
            nome = (form.cleaned_data or {}).get("nome", "").strip()
            if not nome or (self.can_delete and self._should_delete_form(form)):
                continue
            if nome.casefold() in nomes:
                raise forms.ValidationError(_("A opção %(nome)s aparece duas vezes.") % {"nome": nome})
            nomes.append(nome.casefold())
        if not nomes:
            raise forms.ValidationError(_("Uma lista precisa de pelo menos uma opção."))


OpcoesFormSet = forms.inlineformset_factory(
    Campo, Opcao, fields=["nome"], formset=OpcoesBaseFormSet, extra=3, can_delete=True
)


class CampoDeNumero(forms.DecimalField):
    """Takes numbers as people type them in their language, with or without thousand separators."""

    def to_python(self, value):
        if isinstance(value, str):
            milhar, decimal = formats.get_format("THOUSAND_SEPARATOR"), formats.get_format("DECIMAL_SEPARATOR")
            value = value.strip().replace(" ", "")
            if milhar and milhar != decimal:
                value = value.replace(milhar, "")
            value = value.replace(decimal, ".")
        return super().to_python(value)


class SimOuNao(forms.NullBooleanSelect):
    def __init__(self, attrs=None):
        super().__init__(attrs)
        self.choices = [("unknown", "—"), ("true", _("Sim")), ("false", _("Não"))]


def _campo_do_form(campo, organizacao):
    Tipo = Campo.Tipo
    comum = {"label": campo.nome, "required": False}
    if campo.tipo == Tipo.TEXTO:
        return forms.CharField(max_length=500, **comum)
    if campo.tipo == Tipo.PARAGRAFO:
        return forms.CharField(max_length=5000, widget=forms.Textarea(attrs={"rows": 3}), **comum)
    if campo.tipo == Tipo.NUMERO:
        return CampoDeNumero(max_digits=15, decimal_places=2, localize=True, **comum)
    if campo.tipo == Tipo.DATA:
        return forms.DateField(widget=CampoDeData, **comum)
    if campo.tipo == Tipo.SIM_NAO:
        return forms.NullBooleanField(widget=SimOuNao, **comum)
    if campo.tipo == Tipo.LINK:
        return forms.URLField(max_length=500, assume_scheme="https", **comum)
    if campo.tipo == Tipo.PESSOA:
        return forms.ModelChoiceField(queryset=pessoas_da_organizacao(organizacao), empty_label="—", **comum)
    if campo.tipo == Tipo.LISTA:
        return forms.ModelChoiceField(queryset=campo.opcoes.all(), empty_label="—", **comum)
    return forms.ModelMultipleChoiceField(queryset=campo.opcoes.all(), widget=forms.CheckboxSelectMultiple, **comum)


class ValoresForm(forms.Form):
    """A card's values for some custom fields, one form field per custom field (`campo_<pk>`)."""

    def __init__(self, *args, campos, valores, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.campos = {}
        for campo in campos:
            nome = f"campo_{campo.pk}"
            self.fields[nome] = _campo_do_form(campo, organizacao)
            self.campos[nome] = campo
            if campo.pk in valores:
                self.initial[nome] = valores[campo.pk].valor()

    def valores(self):
        """The cleaned values by field."""
        return {campo: self.cleaned_data[nome] for nome, campo in self.campos.items()}
