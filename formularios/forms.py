from django import forms
from django.core import signing
from django.utils.translation import gettext_lazy as _

from modulos.importacao import normalizar
from modulos.respostas import ARQUIVO
from trabalho.forms import CampoDeData, CampoDeNumero
from trabalho.models import Coluna, Fluxo

from .models import Formulario, Pergunta, separar_opcoes

ASSINATURA = "formularios.aberto-em"
ARQUIVOS_POR_PERGUNTA = 5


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


class PerguntaForm(forms.ModelForm):
    destino = forms.ChoiceField(
        label=_("A resposta também vai para"),
        required=False,
        error_messages={"invalid_choice": _("Este lugar não existe no fluxo da coluna escolhida. Escolha outro.")},
    )

    class Meta:
        model = Pergunta
        fields = ["rotulo", "tipo", "obrigatoria", "opcoes", "destino", "titulo", "ordem"]
        widgets = {"opcoes": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, lugares, membro, **kwargs):
        super().__init__(*args, **kwargs)
        self.lugares = lugares
        self.fields["destino"].choices = [("", _("Só a descrição do card")), *lugares.opcoes(membro, self.instance.destino)]
        if lugares.de_arquivos is None and self.instance.tipo != ARQUIVO:
            self.fields["tipo"].choices = [opcao for opcao in self.fields["tipo"].choices if opcao[0] != ARQUIVO]

    def clean(self):
        dados = super().clean()
        tipo, destino = dados.get("tipo"), self.lugares.destinos.get(dados.get("destino"))
        if tipo == ARQUIVO:
            dados["destino"] = ""
            if dados.get("titulo"):
                self.add_error("titulo", _("Um arquivo não dá nome ao card."))
        elif tipo and destino is not None:
            if tipo not in destino.tipos:
                self.add_error(
                    "destino",
                    _("“%(lugar)s” não recebe respostas do tipo “%(tipo)s”.")
                    % {"lugar": destino.titulo, "tipo": Pergunta.Tipo(tipo).label},
                )
            elif tipo == Pergunta.Tipo.LISTA and destino.opcoes is not None:
                existentes = {normalizar(opcao) for opcao in destino.opcoes}
                faltam = [opcao for opcao in separar_opcoes(dados.get("opcoes", "")) if normalizar(opcao) not in existentes]
                if faltam:
                    self.add_error(
                        "opcoes",
                        _("“%(lugar)s” não tem estas opções: %(opcoes)s.")
                        % {"lugar": destino.titulo, "opcoes": ", ".join(faltam)},
                    )
        return dados


class PerguntasBaseFormSet(forms.BaseInlineFormSet):
    def clean(self):
        super().clean()
        restantes, titulos, destinos = 0, 0, set()
        for form in self.forms:
            if not form.cleaned_data or (self.can_delete and self._should_delete_form(form)):
                continue
            restantes += 1
            titulos += bool(form.cleaned_data.get("titulo"))
            if form.cleaned_data.get("tipo") == Pergunta.Tipo.LISTA and not form.cleaned_data.get("opcoes", "").strip():
                form.add_error("opcoes", _("Escreva as opções da lista, uma por linha."))
            destino = form.cleaned_data.get("destino")
            if destino and destino in destinos:
                form.add_error("destino", _("Outra pergunta já vai para este lugar."))
            destinos.add(destino)
        if restantes == 0:
            raise forms.ValidationError(_("O formulário precisa de pelo menos uma pergunta."))
        if titulos > 1:
            raise forms.ValidationError(_("Só uma pergunta pode dar o título ao card."))


PerguntasFormSet = forms.inlineformset_factory(
    Formulario,
    Pergunta,
    form=PerguntaForm,
    formset=PerguntasBaseFormSet,
    extra=2,
    can_delete=True,
)


class SimOuNao(forms.TypedChoiceField):
    def __init__(self, **kwargs):
        super().__init__(choices=[("", "—"), ("sim", _("Sim")), ("nao", _("Não"))], **kwargs)


class EscolherArquivos(forms.ClearableFileInput):
    allow_multiple_selected = True


class CampoDeArquivos(forms.FileField):
    """Some files at once, as a list."""

    widget = EscolherArquivos

    def clean(self, data, initial=None):
        if not data:
            return [arquivo for arquivo in [super().clean(None, initial)] if arquivo]
        if len(data) > ARQUIVOS_POR_PERGUNTA:
            raise forms.ValidationError(_("Mande até %(total)s arquivos.") % {"total": ARQUIVOS_POR_PERGUNTA})
        return [super(CampoDeArquivos, self).clean(arquivo, initial) for arquivo in data]


class RespostaForm(forms.Form):
    """The public form: one field per question, a field people do not see (robots fill it) and the signed time the
    page was opened (answers sent too soon after are refused)."""

    # robots fill every field; people never see this one
    site = forms.CharField(required=False, widget=forms.TextInput(attrs={"tabindex": "-1", "autocomplete": "off"}))
    aberto_em = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, formulario, lugares, **kwargs):
        super().__init__(*args, **kwargs)
        self.perguntas = {}
        self.lugares = lugares
        for pergunta in formulario.perguntas.all():
            if pergunta.tipo == ARQUIVO and lugares.de_arquivos is None:
                continue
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

    def clean(self):
        dados = super().clean()
        if arquivos := self.arquivos():
            try:
                self.lugares.conferir(self.lugares.de_arquivos, arquivos)
            except forms.ValidationError as erro:
                self.add_error(next(nome for nome in self._de_arquivos() if dados.get(nome)), erro)
        return dados

    def _de_arquivos(self):
        return [nome for nome, pergunta in self.perguntas.items() if pergunta.tipo == ARQUIVO]

    def arquivos(self):
        """Every file sent with the answers."""
        return [arquivo for nome in self._de_arquivos() for arquivo in self.cleaned_data.get(nome, [])]

    def para_os_modulos(self):
        """The answers that also go somewhere else, as {code of the place: value} (see `modulos.respostas`)."""
        valores = {self.lugares.de_arquivos: self.arquivos()} if self.arquivos() else {}
        for nome, pergunta in self.perguntas.items():
            valor = self.cleaned_data.get(nome)
            if pergunta.destino and valor not in (None, ""):
                valores[pergunta.destino] = valor == "sim" if pergunta.tipo == Pergunta.Tipo.SIM_NAO else valor
        return valores

    def respostas(self):
        """The answers, as [(question, text)], in the questions' order, leaving out the empty ones."""
        pares = []
        for nome, pergunta in self.perguntas.items():
            valor = self.cleaned_data.get(nome)
            if valor in (None, "", []):
                continue
            if pergunta.tipo == Pergunta.Tipo.DATA:
                valor = valor.isoformat()
            elif pergunta.tipo == Pergunta.Tipo.SIM_NAO:
                valor = str(_("Sim") if valor == "sim" else _("Não"))
            elif pergunta.tipo == ARQUIVO:
                valor = ", ".join(arquivo.name for arquivo in valor)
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
    if pergunta.tipo == Tipo.ARQUIVO:
        return CampoDeArquivos(**comum)
    return forms.CharField(max_length=300, **comum)
