"""The forms of custom fields: defining one, with its choices, and filling in their values."""

from django import forms
from django.utils.translation import gettext_lazy as _

from trabalho.forms import CampoDeData, CampoDeNumero, pessoas_da_organizacao

from .modelos import CampoBase, Tipo


class CampoFormBase(forms.ModelForm):
    """The form that defines a field. The module's own says, in `irmaos()`, among which fields the name has to be the
    only one, and the messages for when it is not and for a change of type that would leave values behind."""

    NOME_REPETIDO = None
    TIPO_EM_USO = None

    def irmaos(self):
        raise NotImplementedError

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk is None and not self.is_bound:
            self.initial["ordem"] = self.irmaos().count() + 1

    def clean_nome(self):
        nome = self.cleaned_data["nome"].strip()
        if self.irmaos().filter(nome__iexact=nome).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(self.NOME_REPETIDO)
        return nome

    def clean_tipo(self):
        tipo = self.cleaned_data["tipo"]
        mudou = self.instance.pk is not None and tipo != self.instance.tipo
        if mudou and self.instance.valores.exists():
            raise forms.ValidationError(self.TIPO_EM_USO)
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


def formset_de_opcoes(modelo_do_campo, modelo_da_opcao):
    return forms.inlineformset_factory(
        modelo_do_campo, modelo_da_opcao, fields=["nome"], formset=OpcoesBaseFormSet, extra=3, can_delete=True
    )


class SimOuNao(forms.NullBooleanSelect):
    def __init__(self, attrs=None):
        super().__init__(attrs)
        self.choices = [("unknown", "—"), ("true", _("Sim")), ("false", _("Não"))]


def campo_do_form(campo, organizacao):
    comum = {"label": campo.nome, "required": False}
    if campo.tipo == Tipo.TEXTO:
        return forms.CharField(max_length=CampoBase.MAXIMO_DE_LETRAS[Tipo.TEXTO], **comum)
    if campo.tipo == Tipo.PARAGRAFO:
        return forms.CharField(
            max_length=CampoBase.MAXIMO_DE_LETRAS[Tipo.PARAGRAFO], widget=forms.Textarea(attrs={"rows": 3}), **comum
        )
    if campo.tipo == Tipo.NUMERO:
        return CampoDeNumero(max_digits=15, decimal_places=2, localize=True, **comum)
    if campo.tipo == Tipo.DATA:
        return forms.DateField(widget=CampoDeData, **comum)
    if campo.tipo == Tipo.SIM_NAO:
        return forms.NullBooleanField(widget=SimOuNao, **comum)
    if campo.tipo == Tipo.LINK:
        return forms.URLField(max_length=CampoBase.MAXIMO_DE_LETRAS[Tipo.LINK], assume_scheme="https", **comum)
    if campo.tipo == Tipo.PESSOA:
        return forms.ModelChoiceField(queryset=pessoas_da_organizacao(organizacao), empty_label="—", **comum)
    if campo.tipo == Tipo.LISTA:
        return forms.ModelChoiceField(queryset=campo.opcoes.all(), empty_label="—", **comum)
    return forms.ModelMultipleChoiceField(queryset=campo.opcoes.all(), widget=forms.CheckboxSelectMultiple, **comum)


class ValoresForm(forms.Form):
    """The values for some custom fields, one form field per custom field (`campo_<pk>`)."""

    def __init__(self, *args, campos, valores, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.campos = {}
        for campo in campos:
            nome = f"campo_{campo.pk}"
            self.fields[nome] = campo_do_form(campo, organizacao)
            self.campos[nome] = campo
            if campo.pk in valores:
                self.initial[nome] = valores[campo.pk].valor()

    def valores(self):
        """The cleaned values by field."""
        return {campo: self.cleaned_data[nome] for nome, campo in self.campos.items()}
