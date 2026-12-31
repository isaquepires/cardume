from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils.dates import WEEKDAYS
from django.utils.translation import gettext_lazy as _

from modulos.registro import acoes_de_automacao
from organizacoes.models import Equipe
from trabalho import status as situacao
from trabalho.forms import equipes_da_organizacao, pessoas_da_organizacao
from trabalho.models import Coluna, Fluxo, Tag

from .models import Automacao
from .resumo import acoes_dos_modulos

UNIDADES = {"minutos": 1, "horas": 60, "dias": 60 * 24}
PRAZOS = [
    ("", _("Não mudar")),
    ("hoje", _("Contar os dias a partir de hoje")),
    ("atual", _("Contar os dias a partir do prazo atual")),
    ("tirar", _("Tirar o prazo")),
]
SIGILOS = [("", _("Não mudar")), ("secreto", _("Deixar secreto")), ("aberto", _("Tirar o sigilo"))]
# the actions as the page shows them: each group's title, what it is about, and its lines of fields
GRUPOS = [
    (
        _("Onde o card fica"),
        _("mover, pôr em outro fluxo, tirar deste"),
        [["mover_para"], ["vincular_a"], ["tirar_do_fluxo"]],
    ),
    (
        _("Status, prazo e tags"),
        _("finalizar, adiar, marcar"),
        [["status"], ["prazo_de", "prazo_dias"], ["adicionar_tag", "remover_tag"]],
    ),
    (_("Pessoas e sigilo"), _("líder, equipe, card secreto"), [["lider"], ["equipe_por"], ["equipes_por"], ["equipe_tirar"], ["sigilo"]]),
    (
        _("Tarefas e cards filhos"),
        _("criar uma tarefa, criar um card"),
        [["tarefa_titulo"], ["tarefa_responsavel", "tarefa_prazo_em_dias"], ["filho_titulo"]],
    ),
]
# what makes the rule do something: the other fields only complete one of these
ACOES = [
    "mover_para", "vincular_a", "tirar_do_fluxo", "status", "prazo_de", "adicionar_tag", "remover_tag", "lider", "equipe_por",
    "equipes_por", "equipe_tirar", "sigilo", "tarefa_titulo", "filho_titulo",
]


class ColunaDeOutroFluxo(forms.ModelChoiceField):
    def label_from_instance(self, coluna):
        return f"{coluna.fluxo.nome} → {coluna.nome}"


def _preenchido(campo):
    # "unknown" is what a yes-or-no box sends for neither
    return campo.value() not in (None, "", False, [], "unknown")


def _opcional(campo, vazio="—"):
    campo.required = False
    if hasattr(campo, "empty_label"):
        campo.empty_label = vazio
    return campo


class HorarioForm(forms.Form):
    dias = forms.TypedMultipleChoiceField(
        label=_("Dias de trabalho"), choices=WEEKDAYS.items(), coerce=int, widget=forms.CheckboxSelectMultiple
    )
    inicio = forms.TimeField(label=_("Das"), widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    fim = forms.TimeField(label=_("Às"), widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))

    def clean(self):
        dados = super().clean()
        inicio, fim = dados.get("inicio"), dados.get("fim")
        if inicio and fim and (fim.hour * 60 + fim.minute) - (inicio.hour * 60 + inicio.minute) < 60:
            self.add_error("fim", _("O fim precisa ser pelo menos uma hora depois do começo, no mesmo dia."))
        return dados


class AutomacaoForm(forms.Form):
    """One form for the whole rule: when (column, trigger, delay), if (conditions) and then (actions). Each action
    appears once and runs in this order; the rule needs at least one."""

    nome = forms.CharField(label=_("Nome da automação"), max_length=80)
    coluna = forms.ModelChoiceField(label=_("Coluna"), queryset=Coluna.objects.none(), empty_label=None)
    gatilho = forms.ChoiceField(label=_("Quando"), choices=Automacao.Gatilho.choices)
    qual_tarefa = forms.CharField(
        label=_("Qual tarefa"), max_length=200, required=False,
        help_text=_("O título dela, sem diferença entre maiúsculas e minúsculas. Em branco, vale qualquer tarefa. As privadas não contam."),
    )
    atraso = forms.IntegerField(label=_("Esperar"), min_value=0, max_value=100000, initial=0)
    unidade = forms.ChoiceField(
        label=_("Unidade"), choices=[("minutos", _("minutos")), ("horas", _("horas")), ("dias", _("dias"))]
    )
    so_no_horario = forms.BooleanField(label=_("Contar só o horário de trabalho"), required=False)
    # conditions
    se_status = forms.ChoiceField(
        label=_("Se o status for"), required=False
    )
    se_com_tag = forms.ModelChoiceField(label=_("Se tiver a tag"), queryset=Tag.objects.none())
    se_sem_tag = forms.ModelChoiceField(label=_("Se não tiver a tag"), queryset=Tag.objects.none())
    se_sem_lider = forms.BooleanField(label=_("Só se o card estiver sem líder"), required=False)
    # actions
    mover_para = forms.ModelChoiceField(label=_("Mover para a coluna"), queryset=Coluna.objects.none())
    vincular_a = ColunaDeOutroFluxo(label=_("Colocar também no fluxo"), queryset=Coluna.objects.none())
    tirar_do_fluxo = forms.BooleanField(
        label=_("Tirar o card deste fluxo"), required=False,
        help_text=_("Depois de todas as outras ações. O card continua existindo, com o que tem dentro."),
    )
    status = forms.ChoiceField(label=_("Mudar o status para"), required=False)
    prazo_de = forms.ChoiceField(label=_("Prazo do card"), choices=PRAZOS, required=False)
    prazo_dias = forms.IntegerField(
        label=_("Dias"), min_value=0, max_value=3650, required=False,
        help_text=_("Hoje é o dia em que a automação roda. Um card sem prazo também conta a partir de hoje."),
    )
    adicionar_tag = forms.ModelChoiceField(label=_("Pôr a tag"), queryset=Tag.objects.none())
    remover_tag = forms.ModelChoiceField(label=_("Tirar a tag"), queryset=Tag.objects.none())
    lider = forms.ModelChoiceField(label=_("Pôr como líder"), queryset=get_user_model().objects.none())
    equipe_por = forms.ModelMultipleChoiceField(
        label=_("Pôr na equipe"), queryset=get_user_model().objects.none(), required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    equipes_por = forms.ModelMultipleChoiceField(
        label=_("Pôr equipes inteiras"), queryset=Equipe.objects.none(), required=False, widget=forms.CheckboxSelectMultiple,
        help_text=_("Quem estiver na equipe no dia em que a automação rodar."),
    )
    equipe_tirar = forms.ModelMultipleChoiceField(
        label=_("Tirar da equipe"), queryset=get_user_model().objects.none(), required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    sigilo = forms.ChoiceField(
        label=_("Sigilo do card"), choices=SIGILOS, required=False,
        help_text=_("Só administradores e quem participa do card veem um card secreto."),
    )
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

    def __init__(self, *args, fluxo, membro, regra=None, **kwargs):
        super().__init__(*args, **kwargs)
        organizacao = membro.organizacao
        self.fluxo = fluxo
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
        for nome in ("lider", "equipe_por", "equipe_tirar"):
            self.fields[nome].queryset = pessoas
        self.fields["equipes_por"].queryset = equipes_da_organizacao(organizacao)
        if not self.fields["equipes_por"].queryset.exists():
            del self.fields["equipes_por"]
        for nome in ("se_com_tag", "se_sem_tag", "mover_para", "vincular_a", "adicionar_tag", "remover_tag", "lider"):
            _opcional(self.fields[nome])
        de_agora = (regra.condicoes.get("status", ""), regra.acoes.get("status", "")) if regra else ("", "")
        self.fields["se_status"].choices = [
            ("", _("Qualquer status")), *situacao.para_procurar(organizacao, de_agora[0])
        ]
        self.fields["status"].choices = [("", _("Não mudar")), *situacao.para_dar(organizacao, de_agora[1])]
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
        if not organizacao.recursos["cards_secretos"]:
            del self.fields["sigilo"]

        # the modules' actions, each with its own form; what the rule asks of a module that is off, or that this
        # person may not set up, stays as it is
        self.dos_modulos = {}
        guardadas = dict((regra.acoes.get("modulos") if regra else None) or {})
        for codigo, acao in acoes_de_automacao(fluxo).items():
            if acao.permissao and not membro.pode(acao.permissao):
                continue
            form = acao.formulario(
                fluxo, membro, data=self.data if self.is_bound else None,
                initial=acao.para_formulario(guardadas.get(codigo) or {}), prefix=codigo,
            )
            if form is not None:
                self.dos_modulos[codigo] = (acao, form)
                guardadas.pop(codigo, None)
        self.fora_do_alcance = guardadas

    def is_valid(self):
        return super().is_valid() and all(form.is_valid() for _acao, form in self.dos_modulos.values())

    def fora_do_alcance_em_palavras(self):
        return acoes_dos_modulos(self.fluxo, {"modulos": self.fora_do_alcance})

    def _acoes_dos_modulos(self):
        """What to keep of the modules' actions, from the valid forms."""
        feitas = {codigo: acao.para_guardar(form) for codigo, (acao, form) in self.dos_modulos.items() if form.is_valid()}
        return {codigo: acao for codigo, acao in {**self.fora_do_alcance, **feitas}.items() if acao}

    def grupos(self):
        """The groups of actions for the page, each open when something in it is filled in or has an error."""
        for titulo, resumo, linhas in GRUPOS:
            linhas = [[self[nome] for nome in linha if nome in self.fields] for linha in linhas]
            campos = [campo for linha in linhas for campo in linha]
            if campos:
                yield {
                    "titulo": titulo,
                    "resumo": resumo,
                    "linhas": [linha for linha in linhas if linha],
                    "aberto": any(_preenchido(campo) or campo.errors for campo in campos),
                }
        for acao, form in self.dos_modulos.values():
            yield {
                "titulo": acao.titulo,
                "resumo": acao.resumo,
                "linhas": [[campo] for campo in form],
                "erros": form.non_field_errors(),
                "aberto": bool(form.errors) or any(_preenchido(campo) for campo in form),
            }

    def clean(self):
        dados = super().clean()
        com_erro = any(nome in self.errors for nome in ACOES) or any(form.errors for _acao, form in self.dos_modulos.values())
        if not com_erro and not any(dados.get(nome) for nome in ACOES) and not self._acoes_dos_modulos():
            raise ValidationError(_("Escolha pelo menos uma ação em Então."))
        if dados.get("gatilho") == Automacao.Gatilho.ENTROU and dados.get("mover_para") and dados.get("mover_para") == dados.get("coluna"):
            self.add_error("mover_para", _("O card já está nesta coluna quando a automação roda."))
        if dados.get("adicionar_tag") and dados.get("adicionar_tag") == dados.get("remover_tag"):
            self.add_error("remover_tag", _("Não dá para pôr e tirar a mesma tag."))
        if dados.get("mover_para") and dados.get("tirar_do_fluxo"):
            self.add_error("tirar_do_fluxo", _("Escolha entre mover o card e tirá-lo do fluxo."))
        if dados.get("prazo_de") in ("hoje", "atual") and dados.get("prazo_dias") is None and "prazo_dias" not in self.errors:
            self.add_error("prazo_dias", _("Diga quantos dias."))
        if dados.get("prazo_dias") is not None and not dados.get("prazo_de"):
            self.add_error("prazo_de", _("Escolha a partir de quando contar os dias."))
        if set(dados.get("equipe_por") or []) & set(dados.get("equipe_tirar") or []):
            self.add_error("equipe_tirar", _("Não dá para pôr e tirar a mesma pessoa."))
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

        def pks(nome):
            return [objeto.pk for objeto in dados.get(nome) or []]

        responsavel, prazo = dados.get("tarefa_responsavel") or "", {}
        if dados.get("prazo_de"):
            prazo = {"de": dados["prazo_de"]}
            if prazo["de"] != "tirar":
                prazo["dias"] = dados["prazo_dias"]
        condicoes = {
            "status": dados.get("se_status") or "",
            "com_tag": pk("se_com_tag"),
            "sem_tag": pk("se_sem_tag"),
            "sem_lider": dados.get("se_sem_lider", False),
            "tarefa": dados.get("qual_tarefa", "").strip() if dados["gatilho"] == Automacao.Gatilho.TAREFA_CONCLUIDA else "",
        }
        acoes = {
            "mover_para": pk("mover_para"),
            "vincular_a": pk("vincular_a"),
            "status": dados.get("status") or "",
            "adicionar_tag": pk("adicionar_tag"),
            "remover_tag": pk("remover_tag"),
            "prazo": prazo,
            "lider": pk("lider"),
            "equipe_por": pks("equipe_por"),
            "equipes_por": pks("equipes_por"),
            "equipe_tirar": pks("equipe_tirar"),
            "sigilo": dados.get("sigilo") or "",
            "tirar_do_fluxo": dados.get("tirar_do_fluxo", False),
            "tarefa": {
                "titulo": dados.get("tarefa_titulo", "").strip(),
                "responsavel": responsavel if responsavel in ("", "lider") else int(responsavel),
                "prazo_em_dias": dados.get("tarefa_prazo_em_dias"),
            },
            "card_filho": {"titulo": dados.get("filho_titulo", "").strip()},
        }
        modulos = self._acoes_dos_modulos()
        if modulos:
            acoes["modulos"] = modulos
        return {
            "nome": dados["nome"].strip(),
            "coluna": dados["coluna"],
            "gatilho": dados["gatilho"],
            "atraso_em_minutos": dados["atraso"] * UNIDADES[dados["unidade"]],
            "contagem": self._contagem(),
            "condicoes": {chave: valor for chave, valor in condicoes.items() if valor},
            "acoes": acoes,
            "ativa": dados.get("ativa", False),
        }

    def _contagem(self):
        """A wait of days counts the days people work; one of hours or minutes, or none, the time they are at work."""
        contagem, dados = Automacao.Contagem, self.cleaned_data
        if not dados.get("so_no_horario"):
            return contagem.CORRIDA
        return contagem.DIAS_UTEIS if dados["unidade"] == "dias" and dados["atraso"] else contagem.HORAS_UTEIS

    @staticmethod
    def inicial(regra):
        """The form's initial data for an existing rule."""
        minutos = regra.atraso_em_minutos
        # 24 working hours are not one day
        unidades = ("horas",) if regra.contagem == Automacao.Contagem.HORAS_UTEIS else ("dias", "horas")
        unidade = next((nome for nome in unidades if minutos and minutos % UNIDADES[nome] == 0), "minutos")
        condicoes, acoes = regra.condicoes, regra.acoes
        tarefa, filho, prazo = (acoes.get(chave) or {} for chave in ("tarefa", "card_filho", "prazo"))
        return {
            "nome": regra.nome,
            "coluna": regra.coluna_id,
            "gatilho": regra.gatilho,
            "qual_tarefa": regra.condicoes.get("tarefa", ""),
            "atraso": minutos // UNIDADES[unidade],
            "unidade": unidade,
            "so_no_horario": regra.contagem != Automacao.Contagem.CORRIDA,
            "se_status": condicoes.get("status", ""),
            "se_com_tag": condicoes.get("com_tag"),
            "se_sem_tag": condicoes.get("sem_tag"),
            "se_sem_lider": condicoes.get("sem_lider", False),
            "mover_para": acoes.get("mover_para"),
            "vincular_a": acoes.get("vincular_a"),
            "status": acoes.get("status", ""),
            "adicionar_tag": acoes.get("adicionar_tag"),
            "remover_tag": acoes.get("remover_tag"),
            "prazo_de": prazo.get("de", ""),
            "prazo_dias": prazo.get("dias"),
            "lider": acoes.get("lider"),
            "equipe_por": acoes.get("equipe_por"),
            "equipes_por": acoes.get("equipes_por"),
            "equipe_tirar": acoes.get("equipe_tirar"),
            "sigilo": acoes.get("sigilo", ""),
            "tirar_do_fluxo": acoes.get("tirar_do_fluxo", False),
            "tarefa_titulo": tarefa.get("titulo", ""),
            "tarefa_responsavel": str(tarefa.get("responsavel") or ""),
            "tarefa_prazo_em_dias": tarefa.get("prazo_em_dias"),
            "filho_titulo": filho.get("titulo", ""),
            "ativa": regra.ativa,
        }
