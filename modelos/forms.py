from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from .grupos import MAXIMO_DE_DIAS, MAXIMO_DE_TAREFAS
from .models import GrupoPronto


class GrupoProntoForm(forms.Form):
    nome = forms.CharField(
        label=gettext_lazy("Nome do grupo"), max_length=80, help_text=gettext_lazy("É o nome que o grupo recebe no card.")
    )

    def __init__(self, *args, organizacao, pronto=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.outros = GrupoPronto.objects.filter(organizacao=organizacao)
        if pronto is not None:
            self.outros = self.outros.exclude(pk=pronto.pk)
            self.initial.setdefault("nome", pronto.nome)

    def clean_nome(self):
        nome = self.cleaned_data["nome"].strip()
        if self.outros.filter(nome__iexact=nome).exists():
            raise ValidationError(_("Já existe um grupo pronto com esse nome."))
        return nome


class TarefaProntaForm(forms.Form):
    titulo = forms.CharField(label=gettext_lazy("Tarefa"), max_length=200, required=False)
    prazo_em_dias = forms.IntegerField(label=gettext_lazy("Prazo, em dias"), min_value=0, max_value=MAXIMO_DE_DIAS, required=False)
    do_lider = forms.BooleanField(label=gettext_lazy("Do líder do card"), required=False)
    marco = forms.BooleanField(label=gettext_lazy("Marco de entrega"), required=False)

    def __init__(self, *args, com_marcos=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not com_marcos:
            del self.fields["marco"]


class TarefasProntasBaseFormSet(forms.BaseFormSet):
    def clean(self):
        if not any(self.errors) and not self.tarefas():
            raise ValidationError(_("Escreva pelo menos uma tarefa."))

    def tarefas(self):
        """The tasks filled in, in order. One whose title was erased goes away."""
        return [form.cleaned_data for form in self.forms if form.cleaned_data.get("titulo")]


TarefasProntasFormSet = forms.formset_factory(
    TarefaProntaForm, formset=TarefasProntasBaseFormSet, extra=5, max_num=MAXIMO_DE_TAREFAS, validate_max=True
)
