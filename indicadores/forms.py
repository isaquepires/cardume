from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from trabalho import status as situacao
from trabalho.models import Fluxo, Tag

from .models import Indicador

TODOS = tuple(Indicador.Tipo.values)
# the types that use each field; the form page hides the others and clean() empties them
PARA = {
    "agrupar_por": (Indicador.Tipo.AGRUPADO,),
    "fluxo": TODOS,
    "semanas": (Indicador.Tipo.VAZAO, Indicador.Tipo.LEAD_TIME),
    "status": (Indicador.Tipo.NUMERO, Indicador.Tipo.AGRUPADO, Indicador.Tipo.LISTA),
    "prazo": (Indicador.Tipo.NUMERO, Indicador.Tipo.AGRUPADO, Indicador.Tipo.LISTA),
    "tag": TODOS,
    "lider": TODOS,
}


class PainelForm(forms.Form):
    nome = forms.CharField(label=_("Nome"), max_length=80)
    compartilhado = forms.BooleanField(
        label=_("Mostrar para a organização"), required=False,
        help_text=_("Sem marcar, o painel fica só para você."),
    )
    sugerido = forms.ModelChoiceField(
        label=_("Começar com os indicadores sugeridos para o fluxo"), queryset=Fluxo.objects.none(), required=False,
        empty_label=_("Nenhum: montar do zero"),
        help_text=_("Cards em aberto e atrasados, lead time, cards por coluna e por líder, terminados por semana e os que vencem nos próximos 7 dias. Tudo pode ser mudado depois."),
    )

    def __init__(self, *args, membro, novo=False, **kwargs):
        super().__init__(*args, **kwargs)
        if not membro.pode("indicadores.gerenciar"):
            del self.fields["compartilhado"]
        if novo:
            self.fields["sugerido"].queryset = Fluxo.objects.visiveis_para(membro).filter(arquivado=False)
        else:
            del self.fields["sugerido"]


class IndicadorForm(forms.ModelForm):
    class Meta:
        model = Indicador
        fields = ["tipo", "titulo", "agrupar_por", "fluxo", "semanas", "status", "tag", "lider", "prazo", "largura"]
        help_texts = {
            "agrupar_por": _("Agrupando por fluxo, o indicador conta todos os fluxos que a pessoa vê."),
            "semanas": _("Conta os cards que chegaram a uma coluna do tipo finalizado nessas semanas, contando a atual."),
            "lider": _("“Liderados por quem está vendo” mostra a cada pessoa os próprios cards."),
        }

    def __init__(self, *args, membro, **kwargs):
        super().__init__(*args, **kwargs)
        atual = self.instance.fluxo_id
        self.fields["fluxo"].queryset = Fluxo.objects.visiveis_para(membro).filter(Q(arquivado=False) | Q(pk=atual))
        self.fields["fluxo"].empty_label = _("Todos os fluxos")
        self.fields["tag"].queryset = Tag.objects.filter(organizacao=membro.organizacao)
        self.fields["tag"].empty_label = _("Qualquer tag")
        do_status = situacao.para_procurar(membro.organizacao, self.instance.status)
        self.fields["status"].choices = [("", _("Qualquer status")), *do_status]
        # a type is always chosen, so the page shows its fields from the start
        self.fields["tipo"].choices = Indicador.Tipo.choices
        self.fields["agrupar_por"].choices = Indicador.Agrupar.choices
        self.fields["agrupar_por"].required = False
        # hidden for most types, it falls back to its default when left empty
        self.fields["semanas"].required = False
        if not self.instance.pk:
            self.initial.setdefault("tipo", Indicador.Tipo.NUMERO)
            self.initial.setdefault("agrupar_por", Indicador.Agrupar.COLUNA)

    def clean(self):
        dados = super().clean()
        tipo = dados.get("tipo")
        if not tipo:
            return dados
        for campo, tipos in PARA.items():
            if tipo not in tipos and campo in dados:
                dados[campo] = self.fields[campo].initial if campo == "semanas" else (None if campo in ("fluxo", "tag") else "")
        if tipo == Indicador.Tipo.AGRUPADO:
            dados["agrupar_por"] = dados.get("agrupar_por") or Indicador.Agrupar.COLUNA
            if dados["agrupar_por"] == Indicador.Agrupar.FLUXO:
                dados["fluxo"] = None
        if "semanas" in dados and dados["semanas"] is None:
            dados["semanas"] = 12
        pede_fluxo = tipo in (Indicador.Tipo.VAZAO, Indicador.Tipo.LEAD_TIME) or (
            tipo == Indicador.Tipo.AGRUPADO and dados.get("agrupar_por") == Indicador.Agrupar.COLUNA
        )
        if pede_fluxo and not dados.get("fluxo") and "fluxo" not in self.errors:
            self.add_error("fluxo", _("Escolha o fluxo deste indicador."))
        return dados

    def campos(self):
        """The fields with the classes that say for which types they show."""
        for campo in self:
            tipos = PARA.get(campo.name)
            classes = " ".join(f"para-{tipo}" for tipo in tipos) if tipos else ""
            yield campo, classes
