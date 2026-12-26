from django import forms
from django.contrib.auth import get_user_model
from django.utils.translation import gettext_lazy as _

from arquivos.models import Arquivo
from trabalho.models import Coluna, Fluxo

from .models import Publicacao


class PortalForm(forms.Form):
    boas_vindas = forms.CharField(
        label=_("Texto de abertura"),
        max_length=2000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text=_("Aparece no alto da página inicial do portal, para quem já entrou."),
    )
    coluna = forms.ModelChoiceField(
        label=_("Coluna dos pedidos"),
        queryset=Coluna.objects.none(),
        required=False,
        empty_label=_("Nenhuma (o portal não recebe pedidos)"),
        help_text=_("Cada pedido feito no portal vira um card aqui, já publicado para quem pediu."),
    )
    lider = forms.ModelChoiceField(
        label=_("Líder dos pedidos"),
        queryset=get_user_model().objects.none(),
        required=False,
        empty_label=_("Ninguém"),
        help_text=_("É quem fica sabendo por e-mail quando chega um pedido."),
    )
    mostrar_etapa = forms.BooleanField(
        label=_("Mostrar a quem pediu a coluna em que o pedido está"),
        required=False,
        help_text=_("Os nomes das colunas do fluxo aparecem para o cliente."),
    )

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


class PublicacaoForm(forms.ModelForm):
    class Meta:
        model = Publicacao
        fields = ["titulo", "texto", "fluxo", "mostrar_prazo"]
        labels = {"fluxo": _("Etapa que aparece")}
        help_texts = {
            "titulo": _("Mudar o título do card não muda este."),
            "texto": _("Só o que estiver aqui aparece. A descrição do card não vai para o portal."),
            "fluxo": _("O cliente vê o nome da coluna em que o card está nesse fluxo e quando ele muda de coluna."),
        }
        widgets = {"texto": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, card, membro, **kwargs):
        super().__init__(*args, **kwargs)
        fluxos = Fluxo.objects.visiveis_para(membro).filter(vinculos__card=card).distinct()
        atual = self.instance.fluxo
        if atual is not None and not fluxos.filter(pk=atual.pk).exists() and card.vinculos.filter(fluxo=atual).exists():
            # the stage of a flow this member does not see: it stays, unnamed
            del self.fields["fluxo"]
            self.fluxo_que_nao_ve = atual
        else:
            self.fluxo_que_nao_ve = None
            self.fields["fluxo"].queryset = fluxos
            self.fields["fluxo"].required = False
            self.fields["fluxo"].empty_label = _("Nenhuma")
            self.fields["fluxo"].label_from_instance = lambda fluxo: _("A coluna em %(fluxo)s") % {"fluxo": fluxo.nome}

    @property
    def dados(self):
        """What `servicos.publicar` takes."""
        return {
            "titulo": self.cleaned_data["titulo"],
            "texto": self.cleaned_data["texto"],
            "fluxo": self.fluxo_que_nao_ve or self.cleaned_data.get("fluxo"),
            "mostrar_prazo": self.cleaned_data["mostrar_prazo"],
        }


class RecadoForm(forms.Form):
    """What the team writes, with files that are already on the card."""

    texto = forms.CharField(label=_("Mensagem"), max_length=10000, required=False, widget=forms.Textarea(attrs={"rows": 4}))
    arquivos = forms.ModelMultipleChoiceField(
        label=_("Arquivos do card que vão junto"),
        queryset=Arquivo.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, card, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["arquivos"].queryset = Arquivo.objects.filter(card=card)
        self.tem_arquivos = self.fields["arquivos"].queryset.exists()


# What the contacts fill in


class EntrarForm(forms.Form):
    email = forms.EmailField(label=_("Seu e-mail"), widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}))


class RespostaForm(forms.Form):
    texto = forms.CharField(label=_("Mensagem"), max_length=10000, required=False, widget=forms.Textarea(attrs={"rows": 4}))


class PedidoForm(forms.Form):
    titulo = forms.CharField(label=_("Do que você precisa?"), max_length=200)
    texto = forms.CharField(label=_("Detalhes"), max_length=10000, widget=forms.Textarea(attrs={"rows": 7}))
