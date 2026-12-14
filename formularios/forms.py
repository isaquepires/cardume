from django import forms
from django.core import signing
from django.utils.translation import gettext_lazy as _

from trabalho.forms import CampoDeData, CampoDeNumero
from trabalho.models import Coluna, Fluxo

from .models import Formulario, Pergunta

ASSINATURA = "formularios.aberto-em"


class ColunaDeFluxo(forms.ModelChoiceField):
    def label_from_instance(self, coluna):
        return f"{coluna.fluxo.nome} → {coluna.nome}"


class FormularioForm(forms.ModelForm):
    coluna = ColunaDeFluxo(label=_("Coluna"), queryset=Coluna.objects.none(), help_text=Formulario._meta.get_field("coluna").help_text)

    class Meta:
        model = Formulario
        fields = ["nome", "descricao", "coluna", "publico", "ativo", "agradecimento"]
        widgets = {"descricao": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, membro, **kwargs):
        super().__init__(*args, **kwargs)
        fluxos = Fluxo.objects.visiveis_para(membro).filter(arquivado=False)
        self.fields["coluna"].queryset = (
            Coluna.objects.filter(fluxo__in=fluxos).select_related("fluxo").order_by("fluxo__nome", "ordem")
        )


class PerguntasBaseFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        restantes, titulos = 0, 0
        for form in self.forms:
            if not form.cleaned_data or (self.can_delete and self._should_delete_form(form)):
                continue
            restantes += 1
            titulos += bool(form.cleaned_data.get("titulo"))
            if form.cleaned_data.get("tipo") == Pergunta.Tipo.LISTA and not form.cleaned_data.get("opcoes", "").strip():
                form.add_error("opcoes", _("Escreva as opções da lista, uma por linha."))
        if restantes == 0:
            raise forms.ValidationError(_("O formulário precisa de pelo menos uma pergunta."))
        if titulos > 1:
            raise forms.ValidationError(_("Só uma pergunta pode dar o título ao card."))


PerguntasFormSet = forms.inlineformset_factory(
    Formulario,
    Pergunta,
    fields=["rotulo", "tipo", "obrigatoria", "opcoes", "titulo", "ordem"],
    formset=PerguntasBaseFormSet,
    extra=2,
    can_delete=True,
    widgets={"opcoes": forms.Textarea(attrs={"rows": 2})},
)


class SimOuNao(forms.TypedChoiceField):
    def __init__(self, **kwargs):
        super().__init__(choices=[("", "—"), ("sim", _("Sim")), ("nao", _("Não"))], **kwargs)


class RespostaForm(forms.Form):
    """The public form: one field per question, a field people do not see (robots fill it) and the signed time the
    page was opened (answers sent too soon after are refused)."""

    # robots fill every field; people never see this one
    site = forms.CharField(required=False, widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}))
    aberto_em = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, formulario, **kwargs):
        super().__init__(*args, **kwargs)
        self.perguntas = {}
        for pergunta in formulario.perguntas.all():
            nome = f"pergunta_{pergunta.pk}"
            self.fields[nome] = _campo(pergunta)
            self.perguntas[nome] = pergunta
        if not self.is_bound:
            self.initial["aberto_em"] = signing.TimestampSigner(salt=ASSINATURA).sign("1")

    def clean_aberto_em(self):
        assinado = self.cleaned_data["aberto_em"]
        signer = signing.TimestampSigner(salt=ASSINATURA)
        try:
            signer.unsign(assinado, max_age=24 * 3600)
        except signing.BadSignature as erro:
            raise forms.ValidationError(_("O formulário ficou aberto tempo demais. Recarregue a página e envie de novo.")) from erro
        try:
            signer.unsign(assinado, max_age=3)
        except signing.SignatureExpired:
            return assinado
        raise forms.ValidationError(_("Envio rápido demais. Confira as respostas e envie de novo."))

    def respostas(self):
        """The answers, as [(question, text)], in the questions' order, leaving out the empty ones."""
        pares = []
        for nome, pergunta in self.perguntas.items():
            valor = self.cleaned_data.get(nome)
            if valor in (None, ""):
                continue
            if pergunta.tipo == Pergunta.Tipo.DATA:
                valor = valor.isoformat()
            elif pergunta.tipo == Pergunta.Tipo.SIM_NAO:
                valor = str(_("Sim") if valor == "sim" else _("Não"))
            pares.append((pergunta, str(valor)))
        return pares


def _campo(pergunta):
    Tipo = Pergunta.Tipo
    comum = {"label": pergunta.rotulo, "required": pergunta.obrigatoria}
    if pergunta.tipo == Tipo.PARAGRAFO:
        return forms.CharField(max_length=5000, widget=forms.Textarea(attrs={"rows": 4}), **comum)
    if pergunta.tipo == Tipo.EMAIL:
        return forms.EmailField(**comum)
    if pergunta.tipo == Tipo.TELEFONE:
        return forms.CharField(max_length=40, widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}), **comum)
    if pergunta.tipo == Tipo.NUMERO:
        return CampoDeNumero(max_digits=15, decimal_places=2, localize=True, **comum)
    if pergunta.tipo == Tipo.DATA:
        return forms.DateField(widget=CampoDeData, **comum)
    if pergunta.tipo == Tipo.LISTA:
        opcoes = [("", "—"), *((opcao, opcao) for opcao in pergunta.lista_de_opcoes())]
        return forms.ChoiceField(choices=opcoes, **comum)
    if pergunta.tipo == Tipo.SIM_NAO:
        return SimOuNao(**comum)
    return forms.CharField(max_length=300, **comum)
