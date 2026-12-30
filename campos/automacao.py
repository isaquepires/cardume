"""Filling in custom fields as something the automations do."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django import forms
from django.db.models import prefetch_related_objects
from django.utils import timezone
from django.utils.formats import number_format
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, gettext_noop, ngettext

from modulos.automacao import AcaoDeAutomacao, nota
from organizacoes.models import Membro
from trabalho.forms import pessoas_da_organizacao

from . import servicos
from .forms import campo_do_form
from .models import Campo

Tipo = Campo.Tipo
LIDER = "lider"  # instead of a person: whoever leads the card when the rule runs
MAXIMO_DE_DIAS = 3650


def _campos(fluxo):
    """The flow's fields with their choices, read once for all the rules of a page."""
    prefetch_related_objects([fluxo], "campos__opcoes")
    return list(fluxo.campos.all())


class ValoresParaPreencher(forms.Form):
    """A form field for each custom field of the flow, left empty for the ones the rule does not touch. A rule outlives
    the day it was written, so a date is a number of days from when it runs, and a person may be the card's lead."""

    def __init__(self, *args, fluxo, **kwargs):
        super().__init__(*args, **kwargs)
        self.campos = {}
        for campo in _campos(fluxo):
            nome = f"campo_{campo.pk}"
            self.campos[nome] = campo
            self.fields[nome] = self._campo(campo, fluxo.organizacao)
            if campo.tipo == Tipo.NUMERO and self.initial.get(nome):
                self.initial[nome] = Decimal(self.initial[nome])  # so it shows as people write numbers in their language

    @staticmethod
    def _campo(campo, organizacao):
        if campo.tipo == Tipo.DATA:
            return forms.IntegerField(
                label=campo.nome, min_value=0, max_value=MAXIMO_DE_DIAS, required=False,
                help_text=gettext_lazy("Em dias, a partir de quando a automação roda: 0 é o mesmo dia."),
            )
        if campo.tipo == Tipo.PESSOA:
            pessoas = ((str(pessoa.pk), pessoa.nome_de_exibicao) for pessoa in pessoas_da_organizacao(organizacao))
            return forms.ChoiceField(
                label=campo.nome, required=False, choices=[("", "—"), (LIDER, gettext_lazy("O líder do card")), *pessoas]
            )
        return campo_do_form(campo, organizacao)


class PreencherCampos(AcaoDeAutomacao):
    """Keeps {"valores": {field id: value}}: a choice as its id, several as a list of them, a number as text, a date
    as days, a person as their id or `LIDER`."""

    titulo = gettext_lazy("Campos personalizados")
    resumo = gettext_lazy("preencher os campos deste fluxo")

    def formulario(self, fluxo, membro, **opcoes):
        form = ValoresParaPreencher(fluxo=fluxo, **opcoes)
        return form if form.fields else None

    def para_guardar(self, form):
        valores = {}
        for nome, campo in form.campos.items():
            valor = form.cleaned_data.get(nome)
            if valor is None or valor == "" or (campo.tipo == Tipo.VARIAS and not valor):
                continue
            if campo.tipo == Tipo.LISTA:
                valor = valor.pk
            elif campo.tipo == Tipo.VARIAS:
                valor = [opcao.pk for opcao in valor]
            elif campo.tipo == Tipo.NUMERO:
                valor = str(valor)
            elif campo.tipo == Tipo.PESSOA and valor != LIDER:
                valor = int(valor)
            valores[str(campo.pk)] = valor
        return {"valores": valores} if valores else {}

    def para_formulario(self, acao):
        return {f"campo_{pk}": valor for pk, valor in acao.get("valores", {}).items()}

    def _pares(self, acao, fluxo):
        """The fields the rule fills in that still exist, with what it keeps for each."""
        valores = acao.get("valores", {})
        return [(campo, valores[str(campo.pk)]) for campo in _campos(fluxo) if str(campo.pk) in valores]

    def em_palavras(self, acao, fluxo):
        frases = []
        for campo, valor in self._pares(acao, fluxo):
            frases.append(_("preencher %(campo)s com %(valor)s") % {"campo": campo.nome, "valor": self._mostrar(campo, valor)})
        if len(frases) < len(acao.get("valores", {})):
            frases.append(_("preencher um campo que foi apagado"))
        return frases

    @staticmethod
    def _mostrar(campo, valor):
        if campo.tipo == Tipo.DATA:
            return ngettext("%(n)s dia depois", "%(n)s dias depois", valor) % {"n": valor} if valor else _("o mesmo dia")
        if campo.tipo == Tipo.PESSOA:
            if valor == LIDER:
                return _("o líder do card")
            pessoa = pessoas_da_organizacao(campo.organizacao_id).filter(pk=valor).first()
            return pessoa.nome_de_exibicao if pessoa else _("(pessoa removida)")
        if campo.tipo == Tipo.SIM_NAO:
            return _("Sim") if valor else _("Não")
        if campo.tipo == Tipo.NUMERO:
            numero = Decimal(valor)
            casas = 0 if numero == numero.to_integral_value() else 2
            return number_format(numero, decimal_pos=casas, force_grouping=True)
        if campo.tem_opcoes:
            escolhidas = valor if campo.tipo == Tipo.VARIAS else [valor]
            return ", ".join(opcao.nome for opcao in campo.opcoes.all() if opcao.pk in escolhidas) or _("(opção apagada)")
        return f"“{valor if len(valor) <= 60 else valor[:59].rstrip() + '…'}”"

    def fazer(self, acao, card, fluxo):
        valores, notas, faltam = {}, [], len(acao.get("valores", {}))
        for campo, guardado in self._pares(acao, fluxo):
            if guardado == LIDER and campo.tipo == Tipo.PESSOA and card.lider is None:
                notas.append(nota(gettext_noop("O card não tem líder para pôr em %(campo)s."), campo=campo.nome))
                faltam -= 1
                continue
            valor = self._valor(campo, guardado, card)
            if valor is not None:
                valores[campo] = valor
                faltam -= 1
        alterados = servicos.salvar_valores(card, valores, None)
        if alterados:
            notas.insert(0, nota(gettext_noop("Preencheu: %(campos)s."), campos=", ".join(alterados)))
        if faltam:
            notas.append(nota(gettext_noop("Deixou de preencher o que já não existe: campo, opção ou pessoa.")))
        return notas

    @staticmethod
    def _valor(campo, guardado, card):
        """The value as `servicos.salvar_valores` takes it, or None when what the rule points to is gone."""
        if campo.tipo == Tipo.DATA:
            return timezone.localdate() + timedelta(days=guardado)
        if campo.tipo == Tipo.NUMERO:
            return Decimal(guardado)
        if campo.tipo == Tipo.PESSOA:
            if guardado == LIDER:
                return card.lider
            membro = Membro.objects.filter(organizacao=campo.organizacao_id, usuario=guardado).select_related("usuario").first()
            return membro.usuario if membro else None
        if campo.tem_opcoes:
            opcoes = {opcao.pk: opcao for opcao in campo.opcoes.all()}
            if campo.tipo == Tipo.LISTA:
                return opcoes.get(guardado)
            return [opcoes[pk] for pk in guardado if pk in opcoes] or None
        return guardado

    def exportar(self, acao, fluxo):
        valores = []
        for campo, valor in self._pares(acao, fluxo):
            if campo.tipo == Tipo.PESSOA and valor != LIDER:
                continue
            if campo.tem_opcoes:
                escolhidas = valor if campo.tipo == Tipo.VARIAS else [valor]
                valor = [opcao.nome for opcao in campo.opcoes.all() if opcao.pk in escolhidas]
            valores.append({"campo": campo.nome, "valor": valor})
        return {"valores": valores} if valores else {}

    def importar(self, acao, fluxo):
        # the fields came in just now, after the flow may have been asked for them
        campos = {campo.nome.casefold(): campo for campo in fluxo.campos.prefetch_related("opcoes").all()}
        valores = {}
        for item in acao.get("valores") or []:
            campo = campos.get(str(item.get("campo") or "").strip().casefold())
            valor = self._conferido(campo, item.get("valor")) if campo is not None else None
            if valor is not None:
                valores[str(campo.pk)] = valor
        return {"valores": valores} if valores else {}

    @staticmethod
    def _conferido(campo, valor):
        if campo.tipo == Tipo.DATA:
            return valor if type(valor) is int and 0 <= valor <= MAXIMO_DE_DIAS else None
        if campo.tipo == Tipo.PESSOA:
            return LIDER if valor == LIDER else None
        if campo.tipo == Tipo.SIM_NAO:
            return valor if isinstance(valor, bool) else None
        if campo.tipo == Tipo.NUMERO:
            try:
                numero = Decimal(str(valor)).quantize(Decimal("0.01"))
            except InvalidOperation:
                return None
            return str(numero) if numero.is_finite() and abs(numero) < Decimal(10) ** 13 else None
        if campo.tem_opcoes:
            nomes = {str(nome).strip().casefold() for nome in (valor if isinstance(valor, list) else [valor])}
            escolhidas = [opcao.pk for opcao in campo.opcoes.all() if opcao.nome.casefold() in nomes]
            if campo.tipo == Tipo.LISTA:
                return escolhidas[0] if escolhidas else None
            return escolhidas or None
        texto = str(valor or "").strip()[: Campo.MAXIMO_DE_LETRAS[campo.tipo]]
        return texto or None


acao = PreencherCampos()
