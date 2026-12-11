from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _

from trabalho.forms import pessoas_da_organizacao
from trabalho.models import Card, Coluna, Fluxo, Tag

from .models import Automacao

UNIDADES = {"minutos": 1, "horas": 60, "dias": 60 * 24}
STATUS = [("", _("Não mudar")), *Card.Status.choices]


class ColunaDeOutroFluxo(forms.ModelChoiceField):
    def label_from_instance(self, coluna):
        return f"{coluna.fluxo.nome} → {coluna.nome}"


def _opcional(campo, vazio="—"):
    campo.required = False
    if hasattr(campo, "empty_label"):
        campo.empty_label = vazio
    return campo


class AutomacaoForm(forms.Form):
    """One form for the whole rule: when (column, trigger, delay), if (conditions) and then (actions). Each action
    appears once and runs in this order; the rule needs at least one."""

    nome = forms.CharField(label=_("Nome da automação"), max_length=80)
    coluna = forms.ModelChoiceField(label=_("Coluna"), queryset=Coluna.objects.none(), empty_label=None)
    gatilho = forms.ChoiceField(label=_("Quando"), choices=Automacao.Gatilho.choices)
    atraso = forms.IntegerField(label=_("Esperar"), min_value=0, max_value=100000, initial=0)
    unidade = forms.ChoiceField(
        label=_("Unidade"), choices=[("minutos", _("minutos")), ("horas", _("horas")), ("dias", _("dias"))]
    )
    # conditions
    se_status = forms.ChoiceField(
        label=_("Se o status for"), choices=[("", _("Qualquer status")), *Card.Status.choices], required=False
    )
    se_com_tag = forms.ModelChoiceField(label=_("Se tiver a tag"), queryset=Tag.objects.none())
    se_sem_tag = forms.ModelChoiceField(label=_("Se não tiver a tag"), queryset=Tag.objects.none())
    se_sem_lider = forms.BooleanField(label=_("Só se o card estiver sem líder"), required=False)
    # actions
    mover_para = forms.ModelChoiceField(label=_("Mover para a coluna"), queryset=Coluna.objects.none())
    vincular_a = ColunaDeOutroFluxo(label=_("Colocar também no fluxo"), queryset=Coluna.objects.none())
    status = forms.ChoiceField(label=_("Mudar o status para"), choices=STATUS, required=False)
    adicionar_tag = forms.ModelChoiceField(label=_("Pôr a tag"), queryset=Tag.objects.none())
    remover_tag = forms.ModelChoiceField(label=_("Tirar a tag"), queryset=Tag.objects.none())
    lider = forms.ModelChoiceField(label=_("Pôr como líder"), queryset=get_user_model().objects.none())
    tarefa_titulo = forms.CharField(label=_("Criar a tarefa"), max_length=200, required=False)
    tarefa_responsavel = forms.ChoiceField(label=_("Responsável pela tarefa"), required=False)
    tarefa_prazo_em_dias = forms.IntegerField(
        label=_("Prazo da tarefa, em dias"), min_value=0, max_value=3650, required=False,
        help_text=_("Contados do dia em que a automação roda. Em branco, sem prazo."),
    )
    filho_titulo = forms.CharField(
        label=_("Criar um card filho"), max_length=200, required=False,
        help_text=_("O card filho fica com o mesmo líder."),
    )
    ativa = forms.BooleanField(label=_("Automação ligada"), required=False, initial=True)

    def __init__(self, *args, fluxo, membro, **kwargs):
        super().__init__(*args, **kwargs)
        organizacao = membro.organizacao
        colunas = fluxo.colunas.order_by("ordem", "pk")
        tags = Tag.objects.filter(organizacao=organizacao).order_by("nome")
        pessoas = pessoas_da_organizacao(organizacao)
        outros = Fluxo.objects.visiveis_para(membro).filter(arquivado=False).exclude(pk=fluxo.pk)
        self.fields["coluna"].queryset = colunas
        self.fields["mover_para"].queryset = colunas
        self.fields["vincular_a"].queryset = (
            Coluna.objects.filter(fluxo__in=outros).select_related("fluxo").order_by("fluxo__nome", "ordem")
        )
        for nome in ("se_com_tag", "se_sem_tag", "adicionar_tag", "remover_tag"):
            self.fields[nome].queryset = tags
        self.fields["lider"].queryset = pessoas
        for nome in ("se_com_tag", "se_sem_tag", "mover_para", "vincular_a", "adicionar_tag", "remover_tag", "lider"):
            _opcional(self.fields[nome])
        self.fields["tarefa_responsavel"].choices = [
            ("", _("Ninguém")),
            ("lider", _("O líder do card")),
            *((str(pessoa.pk), pessoa.nome_de_exibicao) for pessoa in pessoas),
        ]
        # actions of core features the organization turned off are not offered
        if not organizacao.recursos["varios_fluxos"]:
            del self.fields["vincular_a"]
        if not organizacao.recursos["cards_filhos"]:
            del self.fields["filho_titulo"]

    def clean(self):
        dados = super().clean()
        acoes = ("mover_para", "vincular_a", "status", "adicionar_tag", "remover_tag", "lider", "tarefa_titulo", "filho_titulo")
        if not any(dados.get(nome) for nome in acoes):
            raise ValidationError(_("Escolha pelo menos uma ação em Então."))
        if dados.get("gatilho") == Automacao.Gatilho.ENTROU and dados.get("mover_para") and dados.get("mover_para") == dados.get("coluna"):
            self.add_error("mover_para", _("O card já está nesta coluna quando a automação roda."))
        if dados.get("adicionar_tag") and dados.get("adicionar_tag") == dados.get("remover_tag"):
            self.add_error("remover_tag", _("Não dá para pôr e tirar a mesma tag."))
        if dados.get("se_com_tag") and dados.get("se_com_tag") == dados.get("se_sem_tag"):
            self.add_error("se_sem_tag", _("Esta condição contradiz a anterior."))
        if dados.get("tarefa_prazo_em_dias") is not None and not dados.get("tarefa_titulo"):
            self.add_error("tarefa_titulo", _("Dê um título à tarefa."))
        return dados

    def campos_da_regra(self):
        """The model fields of the rule, from the cleaned data."""
        dados = self.cleaned_data

        def pk(nome):
            return dados[nome].pk if dados.get(nome) else None

        responsavel = dados.get("tarefa_responsavel") or ""
        condicoes = {
            "status": dados.get("se_status") or "",
            "com_tag": pk("se_com_tag"),
            "sem_tag": pk("se_sem_tag"),
            "sem_lider": dados.get("se_sem_lider", False),
        }
        acoes = {
            "mover_para": pk("mover_para"),
            "vincular_a": pk("vincular_a"),
            "status": dados.get("status") or "",
            "adicionar_tag": pk("adicionar_tag"),
            "remover_tag": pk("remover_tag"),
            "lider": pk("lider"),
            "tarefa": {
                "titulo": dados.get("tarefa_titulo", "").strip(),
                "responsavel": responsavel if responsavel in ("", "lider") else int(responsavel),
                "prazo_em_dias": dados.get("tarefa_prazo_em_dias"),
            },
            "card_filho": {"titulo": dados.get("filho_titulo", "").strip()},
        }
        return {
            "nome": dados["nome"].strip(),
            "coluna": dados["coluna"],
            "gatilho": dados["gatilho"],
            "atraso_em_minutos": dados["atraso"] * UNIDADES[dados["unidade"]],
            "condicoes": {chave: valor for chave, valor in condicoes.items() if valor},
            "acoes": acoes,
            "ativa": dados.get("ativa", False),
        }

    @staticmethod
    def inicial(regra):
        """The form's initial data for an existing rule."""
        minutos = regra.atraso_em_minutos
        unidade = next((nome for nome in ("dias", "horas") if minutos and minutos % UNIDADES[nome] == 0), "minutos")
        condicoes, acoes = regra.condicoes, regra.acoes
        tarefa, filho = acoes.get("tarefa") or {}, acoes.get("card_filho") or {}
        return {
            "nome": regra.nome,
            "coluna": regra.coluna_id,
            "gatilho": regra.gatilho,
            "atraso": minutos // UNIDADES[unidade],
            "unidade": unidade,
            "se_status": condicoes.get("status", ""),
            "se_com_tag": condicoes.get("com_tag"),
            "se_sem_tag": condicoes.get("sem_tag"),
            "se_sem_lider": condicoes.get("sem_lider", False),
            "mover_para": acoes.get("mover_para"),
            "vincular_a": acoes.get("vincular_a"),
            "status": acoes.get("status", ""),
            "adicionar_tag": acoes.get("adicionar_tag"),
            "remover_tag": acoes.get("remover_tag"),
            "lider": acoes.get("lider"),
            "tarefa_titulo": tarefa.get("titulo", ""),
            "tarefa_responsavel": str(tarefa.get("responsavel") or ""),
            "tarefa_prazo_em_dias": tarefa.get("prazo_em_dias"),
            "filho_titulo": filho.get("titulo", ""),
            "ativa": regra.ativa,
        }
