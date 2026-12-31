from django import forms
from django.utils.translation import gettext_lazy as _

from modulos.campos.formularios import CampoFormBase, formset_de_opcoes

from .models import CampoDeContato, Contato, GrupoDeContatos, OpcaoDeContato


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


class CampoForm(CampoFormBase):
    """Defines a custom field of the contacts."""

    NOME_REPETIDO = _("Os contatos já têm um campo com esse nome.")
    TIPO_EM_USO = _("Este campo já tem valores nos contatos. Para usar outro tipo, crie um campo novo.")

    class Meta:
        model = CampoDeContato
        fields = ["nome", "tipo", "na_lista", "ordem"]

    def __init__(self, *args, organizacao, **kwargs):
        self.organizacao = organizacao
        super().__init__(*args, **kwargs)
        self.instance.organizacao = organizacao

    def irmaos(self):
        return self.organizacao.campos_de_contato.all()

    @property
    def onde(self):
        """The field that says where the value shows, for the page shared with the cards' fields."""
        return self["na_lista"]


OpcoesFormSet = formset_de_opcoes(CampoDeContato, OpcaoDeContato)


class ContatoRapidoForm(forms.Form):
    """A new contact made from a card: a name and, if known, an email."""

    nome = forms.CharField(label=_("Nome"), max_length=120)
    email = forms.EmailField(label=_("Email"), required=False)


class EmailForm(forms.Form):
    """An email from a card to some of its contacts."""

    para = forms.ModelMultipleChoiceField(
        label=_("Para"), queryset=Contato.objects.none(), widget=forms.CheckboxSelectMultiple
    )
    assunto = forms.CharField(label=_("Assunto"), max_length=200)
    corpo = forms.CharField(label=_("Mensagem"), widget=forms.Textarea(attrs={"rows": 8}))
    copia = forms.BooleanField(label=_("Mandar uma cópia para mim"), required=False, initial=True)

    def __init__(self, *args, card, **kwargs):
        super().__init__(*args, **kwargs)
        destinatarios = card.contatos.exclude(email="").order_by("nome")
        self.fields["para"].queryset = destinatarios
        self.fields["para"].label_from_instance = lambda contato: f"{contato.nome} <{contato.email}>"
        if not self.is_bound:
            self.initial.setdefault("para", list(destinatarios))
