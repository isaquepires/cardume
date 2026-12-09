from django import forms
from django.contrib.auth import get_user_model

from .models import Coluna, Fluxo, Tag, Tarefa
from .servicos import COLUNAS_PADRAO


def pessoas_da_organizacao(organizacao):
    return get_user_model().objects.filter(participacoes__organizacao=organizacao).order_by("nome", "email")


class CampoDeData(forms.DateInput):
    input_type = "date"

    def __init__(self, attrs=None):
        super().__init__(attrs, format="%Y-%m-%d")


class NovoFluxoForm(forms.Form):
    nome = forms.CharField(max_length=120)
    descricao = forms.CharField(label="Descrição", required=False, widget=forms.Textarea(attrs={"rows": 2}))
    privado = forms.BooleanField(
        required=False, help_text="Só administradores e as pessoas que você incluir no fluxo vão vê-lo."
    )
    colunas = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 5}),
        initial="\n".join(COLUNAS_PADRAO),
        help_text="Uma coluna por linha. A primeira recebe os cards novos e a última junta os finalizados.",
    )

    def clean_colunas(self):
        nomes = [linha.strip() for linha in self.cleaned_data["colunas"].splitlines() if linha.strip()]
        if not nomes:
            raise forms.ValidationError("Escreva pelo menos uma coluna.")
        return nomes


class FluxoForm(forms.ModelForm):
    class Meta:
        model = Fluxo
        fields = ["nome", "descricao", "privado", "membros", "arquivado"]
        widgets = {
            "descricao": forms.Textarea(attrs={"rows": 2}),
            "membros": forms.CheckboxSelectMultiple,
        }
        help_texts = {"arquivado": "Um fluxo arquivado some da lista, mas os cards continuam nele."}

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["membros"].queryset = pessoas_da_organizacao(organizacao)


class ColunaForm(forms.ModelForm):
    class Meta:
        model = Coluna
        fields = ["nome", "tipo", "ordem", "limite_wip", "tempo_estimado_horas"]
        labels = {"limite_wip": "Limite", "tempo_estimado_horas": "Horas previstas"}


class ColunasBaseFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        restantes = 0
        for form in self.forms:
            if not form.has_changed() and form.instance.pk is None:
                continue
            if self.can_delete and self._should_delete_form(form):
                if form.instance.pk and form.instance.vinculos.exists():
                    raise forms.ValidationError(
                        f"A coluna {form.instance.nome} tem cards. Mova os cards antes de apagá-la."
                    )
                continue
            restantes += 1
        if restantes == 0:
            raise forms.ValidationError("O fluxo precisa de pelo menos uma coluna.")


ColunasFormSet = forms.inlineformset_factory(
    Fluxo, Coluna, form=ColunaForm, formset=ColunasBaseFormSet, extra=1, can_delete=True
)


class CardForm(forms.Form):
    titulo = forms.CharField(label="Título", max_length=200)
    descricao = forms.CharField(label="Descrição", required=False, widget=forms.Textarea(attrs={"rows": 6}))
    lider = forms.ModelChoiceField(label="Líder", queryset=None, required=False, empty_label="Sem líder")
    equipe = forms.ModelMultipleChoiceField(queryset=None, required=False, widget=forms.CheckboxSelectMultiple)
    tags = forms.ModelMultipleChoiceField(queryset=None, required=False, widget=forms.CheckboxSelectMultiple)
    prazo = forms.DateField(required=False, widget=CampoDeData)
    secreto = forms.BooleanField(
        required=False, help_text="Só administradores e quem participa do card (líder, equipe, quem criou) vão vê-lo."
    )

    def __init__(self, *args, organizacao, card=None, **kwargs):
        if card is not None and "initial" not in kwargs:
            kwargs["initial"] = {
                "titulo": card.titulo,
                "descricao": card.descricao,
                "lider": card.lider_id,
                "equipe": list(card.equipe.values_list("pk", flat=True)),
                "tags": list(card.tags.values_list("pk", flat=True)),
                "prazo": card.prazo,
                "secreto": card.secreto,
            }
        super().__init__(*args, **kwargs)
        pessoas = pessoas_da_organizacao(organizacao)
        self.fields["lider"].queryset = pessoas
        self.fields["equipe"].queryset = pessoas
        self.fields["tags"].queryset = Tag.objects.filter(organizacao=organizacao)


class TarefaForm(forms.ModelForm):
    class Meta:
        model = Tarefa
        fields = ["titulo", "responsavel", "prazo", "prioridade"]
        widgets = {"prazo": CampoDeData}

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsavel"].queryset = pessoas_da_organizacao(organizacao)
        self.fields["responsavel"].empty_label = "Ninguém"


class TagForm(forms.ModelForm):
    class Meta:
        model = Tag
        fields = ["nome", "cor"]
