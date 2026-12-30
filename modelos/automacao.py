"""A ready-made group of tasks as something the automations put on a card."""

from django import forms
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, gettext_noop

from modulos.automacao import AcaoDeAutomacao, nota

from . import grupos
from .models import GrupoPronto


class GrupoDaAutomacaoForm(forms.Form):
    grupo = forms.ModelChoiceField(
        label=gettext_lazy("Pôr no card o grupo"), queryset=GrupoPronto.objects.none(), required=False, empty_label="—",
        help_text=gettext_lazy("Os prazos contam do dia em que a automação roda. Se o card já tiver um grupo com esse nome, ela não repete."),
    )

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["grupo"].queryset = GrupoPronto.objects.filter(organizacao=organizacao)


class PorGrupoPronto(AcaoDeAutomacao):
    """Keeps {"grupo": id}."""

    titulo = gettext_lazy("Grupo de tarefas pronto")
    resumo = gettext_lazy("várias tarefas de uma vez")

    def formulario(self, fluxo, membro, **opcoes):
        organizacao = fluxo.organizacao
        if not organizacao.recursos["grupos_de_tarefas"] or not GrupoPronto.objects.filter(organizacao=organizacao).exists():
            return None
        return GrupoDaAutomacaoForm(organizacao=organizacao, **opcoes)

    def para_guardar(self, form):
        grupo = form.cleaned_data["grupo"]
        return {"grupo": grupo.pk} if grupo else {}

    def _grupo(self, acao, fluxo):
        return GrupoPronto.objects.filter(organizacao_id=fluxo.organizacao_id, pk=acao["grupo"]).first()

    def em_palavras(self, acao, fluxo):
        grupo = self._grupo(acao, fluxo)
        return [_("pôr no card o grupo de tarefas %(grupo)s") % {"grupo": grupo.nome if grupo else _("(grupo apagado)")}]

    def fazer(self, acao, card, fluxo):
        grupo = self._grupo(acao, fluxo)
        if grupo is None:
            return [nota(gettext_noop("O grupo de tarefas pronto já não existe."))]
        if card.grupos_de_tarefas.filter(nome=grupo.nome).exists():
            return [nota(gettext_noop("O card já tinha o grupo de tarefas %(grupo)s."), grupo=grupo.nome)]
        grupos.usar(grupo, card, None)
        return [nota(gettext_noop("Pôs no card o grupo de tarefas %(grupo)s."), grupo=grupo.nome)]

    def exportar(self, acao, fluxo):
        grupo = self._grupo(acao, fluxo)
        return {"nome": grupo.nome, "tarefas": grupo.tarefas} if grupo else {}

    def importar(self, acao, fluxo):
        """The organization's group with that name or, when it has none, a new one with the tasks that came along."""
        nome, tarefas = str(acao.get("nome") or "").strip()[:80], acao.get("tarefas")
        if not nome:
            return {}
        grupo = GrupoPronto.objects.filter(organizacao_id=fluxo.organizacao_id, nome__iexact=nome).first()
        if grupo is None:
            tarefas = grupos.conferir(tarefa for tarefa in tarefas if isinstance(tarefa, dict)) if isinstance(tarefas, list) else []
            grupo = grupos.salvar(fluxo.organizacao, nome, tarefas) if tarefas else None
        return {"grupo": grupo.pk} if grupo else {}


acao = PorGrupoPronto()
