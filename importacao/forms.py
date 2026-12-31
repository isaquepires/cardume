from django import forms
from django.template.defaultfilters import filesizeformat
from django.utils.translation import gettext_lazy as _

from trabalho.models import Fluxo

from . import servicos


class ArquivoDeOutroForm(forms.Form):
    """A file with something of another module, which says what it should have."""

    arquivo = forms.FileField(label=_("Arquivo"), widget=forms.FileInput(attrs={"accept": ".xlsx,.csv,.tsv,.txt"}))

    def __init__(self, *args, importador=None, **kwargs):
        super().__init__(*args, **kwargs)
        if importador is not None:
            self.fields["arquivo"].help_text = importador.ajuda

    def clean_arquivo(self):
        arquivo = self.cleaned_data["arquivo"]
        if arquivo.size > servicos.TAMANHO_MAXIMO:
            raise forms.ValidationError(
                _("O arquivo passa do tamanho máximo de %(limite)s.") % {"limite": filesizeformat(servicos.TAMANHO_MAXIMO)}
            )
        return arquivo


class ArquivoForm(ArquivoDeOutroForm):
    """The file and where its cards go: a flow the member sees, or a new one if they may create it."""

    arquivo = forms.FileField(
        label=_("Arquivo"),
        widget=forms.FileInput(attrs={"accept": ".xlsx,.csv,.tsv,.txt,.json"}),
        help_text=_(
            "Uma planilha .xlsx ou .csv com uma linha por card e os nomes das colunas no alto, ou o arquivo .json que o "
            "Trello exporta."
        ),
    )
    fluxo = forms.ModelChoiceField(label=_("Para onde vão os cards"), queryset=None)
    nome = forms.CharField(
        label=_("Nome do fluxo novo"),
        max_length=120,
        required=False,
        help_text=_("Em branco, o fluxo leva o nome do quadro do Trello ou do arquivo."),
    )
    privado = forms.BooleanField(
        label=_("Fluxo novo privado"),
        required=False,
        help_text=_("Só administradores e as pessoas que você incluir no fluxo vão vê-lo."),
    )

    def __init__(self, *args, membro, **kwargs):
        super().__init__(*args, **kwargs)
        campo = self.fields["fluxo"]
        campo.queryset = Fluxo.objects.visiveis_para(membro).filter(arquivado=False).order_by("nome")
        if membro.pode("fluxos.criar"):
            campo.required, campo.empty_label = False, _("Um fluxo novo")
        else:
            del self.fields["nome"], self.fields["privado"]

    def principais(self):
        """The fields, but the checkbox."""
        return [campo for campo in self if campo.name != "privado"]


def ler_escolhas(dados, importacao):
    """The choices on the check page. What it does not know is dropped: the plan ignores places that do not exist."""
    atuais = importacao.escolhas
    destinos = [dados.get(f"destino-{i}", atual)[:60] for i, atual in enumerate(atuais["destinos"])]
    etapas = {}
    for chave, coluna in zip(dados.getlist("etapa"), dados.getlist("coluna-da-etapa"), strict=False):
        if coluna.isdecimal() and len(coluna) < 19:
            etapas[chave[:200]] = int(coluna)
    return {
        "destinos": destinos,
        "ordem": dados.get("ordem") if dados.get("ordem") in ("dmy", "mdy") else atuais["ordem"],
        "etapas": {**atuais["etapas"], **etapas},
        "pular_repetidos": "pular_repetidos" in dados if "com_repetidos" in dados else atuais["pular_repetidos"],
        "arquivados": "arquivados" in dados if "com_arquivados" in dados else atuais["arquivados"],
    }
