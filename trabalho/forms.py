from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import formats
from django.utils.html import format_html, format_html_join
from django.utils.translation import gettext_lazy as _

from organizacoes.models import Equipe

from .consultas import colunas_a_mao
from .menu import categorias
from .models import Coluna, Fluxo, GrupoDeTarefas, Tag, Tarefa
from .servicos import HORA_SEM_DIA, colunas_padrao


def pessoas_da_organizacao(organizacao):
    return get_user_model().objects.filter(participacoes__organizacao=organizacao).order_by("nome", "email")


def equipes_da_organizacao(organizacao):
    """The teams to choose from: none when the organization turned them off."""
    return organizacao.equipes.all() if organizacao.recursos["equipes"] else Equipe.objects.none()


def com_quem_ja_esta(pessoas, pk):
    """The people to choose from, with the one chosen before, who may have left the organization: they stay until someone
    chooses another."""
    if pk is None:
        return pessoas
    return get_user_model().objects.filter(Q(pk__in=pessoas.values("pk")) | Q(pk=pk)).order_by("nome", "email")


class CampoDeData(forms.DateInput):
    input_type = "date"

    def __init__(self, attrs=None):
        super().__init__(attrs, format="%Y-%m-%d")


class CampoDeHora(forms.TimeInput):
    input_type = "time"

    def __init__(self, attrs=None):
        super().__init__(attrs, format="%H:%M")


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


class CampoComSugestoes(forms.TextInput):
    """A text box that offers values already in use, without keeping people from writing another one."""

    def __init__(self, attrs=None, sugestoes=()):
        super().__init__(attrs)
        self.sugestoes = sugestoes

    def render(self, name, value, attrs=None, renderer=None):
        attrs = {**(attrs or {})}
        attrs["list"] = f"{attrs.get('id') or name}-sugestoes"
        opcoes = format_html_join("", '<option value="{}"></option>', ((sugestao,) for sugestao in self.sugestoes))
        campo = super().render(name, value, attrs, renderer)
        return format_html('{}<datalist id="{}">{}</datalist>', campo, attrs["list"], opcoes)


class ComCategoria:
    """For the forms with a flow's `categoria`: suggests the ones the member sees, and keeps one written another way
    ("comercial", "Comercial ") from becoming a second one."""

    def sugerir_categorias(self, membro):
        self.categorias = categorias(membro)
        self.fields["categoria"].widget.sugestoes = self.categorias

    def clean_categoria(self):
        categoria = " ".join(self.cleaned_data["categoria"].split())
        return next((usada for usada in self.categorias if usada.casefold() == categoria.casefold()), categoria)


class NovoFluxoForm(ComCategoria, forms.Form):
    nome = forms.CharField(label=_("Nome"), max_length=120)
    descricao = forms.CharField(label=_("Descrição"), required=False, widget=forms.Textarea(attrs={"rows": 2}))
    categoria = forms.CharField(
        label=_("Categoria"),
        required=False,
        max_length=60,
        widget=CampoComSugestoes,
        help_text=Fluxo._meta.get_field("categoria").help_text,
    )
    privado = forms.BooleanField(
        label=_("Privado"),
        required=False,
        help_text=_("Só administradores e as pessoas que você incluir no fluxo vão vê-lo."),
    )
    colunas = forms.CharField(
        label=_("Colunas"),
        widget=forms.Textarea(attrs={"rows": 5}),
        help_text=_("Uma coluna por linha. A primeira recebe os cards novos e a última junta os finalizados."),
    )

    def __init__(self, *args, membro, **kwargs):
        super().__init__(*args, **kwargs)
        self.sugerir_categorias(membro)
        # the suggested columns follow the language of whoever opens the form
        self.fields["colunas"].initial = "\n".join(colunas_padrao())

    def clean_colunas(self):
        nomes = [linha.strip() for linha in self.cleaned_data["colunas"].splitlines() if linha.strip()]
        if not nomes:
            raise forms.ValidationError(_("Escreva pelo menos uma coluna."))
        return nomes


class FluxoForm(ComCategoria, forms.ModelForm):
    class Meta:
        model = Fluxo
        fields = ["nome", "descricao", "categoria", "cor", "privado", "membros", "equipes", "arquivado"]
        widgets = {
            "descricao": forms.Textarea(attrs={"rows": 2}),
            "categoria": CampoComSugestoes,
            "membros": forms.CheckboxSelectMultiple,
            "equipes": forms.CheckboxSelectMultiple,
        }
        help_texts = {"arquivado": _("Um fluxo arquivado some da lista, mas os cards continuam nele.")}

    def __init__(self, *args, membro, **kwargs):
        super().__init__(*args, **kwargs)
        self.sugerir_categorias(membro)
        self.fields["membros"].queryset = pessoas_da_organizacao(membro.organizacao)
        # with teams turned off, the ones the flow is already open to can still be taken out
        equipes = Equipe.objects.filter(
            Q(pk__in=equipes_da_organizacao(membro.organizacao).values("pk")) | Q(pk__in=self.instance.equipes.values("pk"))
        )
        self.fields["equipes"].queryset = equipes
        if not equipes.exists():
            del self.fields["equipes"]


class ColunaForm(forms.ModelForm):
    class Meta:
        model = Coluna
        fields = [
            "nome", "tipo", "ordem", "limite_wip", "tempo_estimado_horas", "sem_entrada_a_mao", "responsavel", "instrucoes",
        ]
        labels = {"limite_wip": _("Limite"), "tempo_estimado_horas": _("Horas previstas")}
        widgets = {"instrucoes": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, pessoas, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsavel"].queryset = com_quem_ja_esta(pessoas, self.instance.responsavel_id)
        self.fields["responsavel"].empty_label = _("Ninguém")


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
                        _("A coluna %(nome)s tem cards. Mova os cards antes de apagá-la.") % {"nome": form.instance.nome}
                    )
                continue
            restantes += 1
        if restantes == 0:
            raise forms.ValidationError(_("O fluxo precisa de pelo menos uma coluna."))


ColunasFormSet = forms.inlineformset_factory(
    Fluxo, Coluna, form=ColunaForm, formset=ColunasBaseFormSet, extra=1, can_delete=True
)


DICA_DO_TEXTO = _(
    "Dá para usar *negrito*, _itálico_, ~riscado~ e listas (linhas que começam com - ou 1.). Os links ficam clicáveis."
)


class CardForm(forms.Form):
    titulo = forms.CharField(label=_("Título"), max_length=200)
    descricao = forms.CharField(
        label=_("Descrição"), required=False, widget=forms.Textarea(attrs={"rows": 6}), help_text=DICA_DO_TEXTO
    )
    lider = forms.ModelChoiceField(label=_("Líder"), queryset=None, required=False, empty_label=_("Sem líder"))
    equipe = forms.ModelMultipleChoiceField(
        label=_("Equipe"), queryset=None, required=False, widget=forms.CheckboxSelectMultiple
    )
    equipe_inteira = forms.ModelChoiceField(
        label=_("Pôr uma equipe inteira"),
        queryset=None,
        required=False,
        empty_label=_("Nenhuma"),
        help_text=_("As pessoas que estão nela hoje entram no card, além das marcadas."),
    )
    tags = forms.ModelMultipleChoiceField(
        label=_("Tags"), queryset=None, required=False, widget=forms.CheckboxSelectMultiple
    )
    prazo = forms.DateField(label=_("Prazo"), required=False, widget=CampoDeData)
    secreto = forms.BooleanField(
        label=_("Secreto"),
        required=False,
        help_text=_("Só administradores e quem participa do card (líder, equipe, quem criou) vão vê-lo."),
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
        self.fields["equipe_inteira"].queryset = equipes_da_organizacao(organizacao)
        if not self.fields["equipe_inteira"].queryset.exists():
            del self.fields["equipe_inteira"]
        # with secret cards turned off, a card's secrecy is left as it is
        if not organizacao.recursos["cards_secretos"]:
            del self.fields["secreto"]

    def clean(self):
        dados = super().clean()
        inteira = dados.pop("equipe_inteira", None)
        if inteira is not None and "equipe" in dados:
            dados["equipe"] = [*dados["equipe"], *inteira.pessoas.exclude(pk__in=dados["equipe"])]
        return dados


class DuplicarCardForm(forms.Form):
    MESMO_LUGAR = ""
    MAXIMO_DE_COPIAS = 10

    titulo = forms.CharField(label=_("Título"), max_length=200)
    coluna = forms.ChoiceField(label=_("Onde colocar"), required=False)
    copias = forms.IntegerField(label=_("Quantas cópias"), min_value=1, max_value=MAXIMO_DE_COPIAS, initial=1)
    pessoas = forms.BooleanField(label=_("Copiar o líder e a equipe"), required=False, initial=True)
    tarefas = forms.BooleanField(label=_("Copiar as tarefas, todas abertas"), required=False, initial=True)
    prazos = forms.BooleanField(label=_("Copiar os prazos"), required=False)

    def __init__(self, *args, card, fluxos, **kwargs):
        kwargs.setdefault("initial", {"titulo": card.titulo})
        super().__init__(*args, **kwargs)
        self.fields["coluna"].choices = [
            (self.MESMO_LUGAR, _("Nos mesmos fluxos e colunas")),
            *colunas_por_fluxo(fluxos),
        ]


def colunas_por_fluxo(fluxos):
    """The choices of a field that picks where to put a card, among the flows' columns, grouped by flow. The columns that
    take no cards by hand are not there."""
    grupos = [(fluxo.nome, [(coluna.pk, coluna.nome) for coluna in colunas_a_mao(fluxo)]) for fluxo in fluxos]
    return [(fluxo, colunas) for fluxo, colunas in grupos if colunas]


class VirarCardForm(forms.Form):
    coluna = forms.ChoiceField(
        label=_("Onde colocar"),
        required=False,
        help_text=_("Quem vê o fluxo escolhido passa a ver o card. Fora de um fluxo, toda a organização vê."),
    )
    filho = forms.BooleanField(label="", required=False, initial=True)

    def __init__(self, *args, tarefa, fluxos, coluna=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["coluna"].choices = [("", _("Em nenhum fluxo")), *colunas_por_fluxo(fluxos)]
        self.fields["coluna"].initial = coluna.pk if coluna else ""
        if tarefa.card is None or not tarefa.organizacao.recursos["cards_filhos"]:
            del self.fields["filho"]
        else:
            self.fields["filho"].label = _("Deixar como card filho do #%(numero)s") % {"numero": tarefa.card.numero}
        if tarefa.privada or (tarefa.card is not None and tarefa.card.secreto):
            self.fields["coluna"].help_text = _("O card será secreto: só quem já vê a tarefa vai participar dele.")


class TarefaForm(forms.ModelForm):
    class Meta:
        model = Tarefa
        fields = ["titulo", "descricao", "responsavel", "prazo", "hora", "prioridade", "tags"]
        widgets = {
            "prazo": CampoDeData,
            "hora": CampoDeHora,
            "descricao": forms.Textarea(attrs={"rows": 3}),
            "tags": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["responsavel"].queryset = pessoas_da_organizacao(organizacao)
        self.fields["responsavel"].empty_label = _("Ninguém")
        self.fields["tags"].queryset = Tag.objects.filter(organizacao=organizacao)
        # turned off, a time already given still counts, and can be taken out
        if not organizacao.recursos["hora_nas_tarefas"] and not self.initial.get("hora"):
            del self.fields["hora"]
        # turned off, a task's tags are left as they are
        if not organizacao.recursos["tags_em_tarefas"] or not self.fields["tags"].queryset.exists():
            del self.fields["tags"]

    def clean(self):
        dados = super().clean()
        if dados.get("hora") is not None and dados.get("prazo") is None and "prazo" not in self.errors:
            self.add_error("prazo", HORA_SEM_DIA)
        return dados


class TarefaDoCardForm(TarefaForm):
    class Meta(TarefaForm.Meta):
        fields = [*TarefaForm.Meta.fields, "grupo", "marco", "privada"]

    def __init__(self, *args, card=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["grupo"].queryset = card.grupos_de_tarefas.all() if card else GrupoDeTarefas.objects.none()
        self.fields["grupo"].empty_label = _("Sem grupo")


class EditarTarefaForm(TarefaDoCardForm):
    """Every field of a task. Give it no `instance`: the services compare the task with the new values, and a model
    form would have changed it already."""

    def __init__(self, *args, tarefa, **kwargs):
        kwargs.setdefault("initial", forms.model_to_dict(tarefa, self.Meta.fields))
        super().__init__(*args, card=tarefa.card, **kwargs)
        self.fields["descricao"].widget.attrs["rows"] = 6
        self.fields["descricao"].help_text = DICA_DO_TEXTO
        self.fields["responsavel"].queryset = com_quem_ja_esta(self.fields["responsavel"].queryset, tarefa.responsavel_id)
        # what the organization turned off, or makes no sense without a card, is left as it is
        recursos = tarefa.organizacao.recursos
        if tarefa.card is None or not recursos["marcos"]:
            del self.fields["marco"]
        if tarefa.card is None or not recursos["tarefas_privadas"]:
            del self.fields["privada"]
        if tarefa.card is None or not recursos["grupos_de_tarefas"] or not self.fields["grupo"].queryset.exists():
            del self.fields["grupo"]


class TagForm(forms.ModelForm):
    class Meta:
        model = Tag
        fields = ["nome", "cor"]
