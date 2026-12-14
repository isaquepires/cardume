from datetime import datetime, time, timedelta

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from trabalho.models import Card


def momento(dia, hora=time.min):
    return timezone.make_aware(datetime.combine(dia, hora))


class CompromissoForm(forms.Form):
    """An event's date and times as people think of them (a day, maybe a start and an end time, maybe a last day),
    turned into the two moments the model keeps. No start time means all day."""

    titulo = forms.CharField(label=_("Título"), max_length=200)
    data = forms.DateField(label=_("Dia"), widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    hora_inicio = forms.TimeField(
        label=_("Começa às"),
        required=False,
        widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        help_text=_("Vazio: o dia todo."),
    )
    hora_fim = forms.TimeField(
        label=_("Termina às"),
        required=False,
        widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        help_text=_("Vazio: uma hora depois."),
    )
    data_fim = forms.DateField(
        label=_("Até o dia"),
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text=_("Para o que dura mais de um dia."),
    )
    local = forms.CharField(label=_("Local"), max_length=200, required=False)
    descricao = forms.CharField(label=_("Descrição"), required=False, widget=forms.Textarea(attrs={"rows": 3}))
    card = forms.IntegerField(label=_("Card nº"), required=False, min_value=1)
    participantes = forms.ModelMultipleChoiceField(
        label=_("Participantes"), queryset=get_user_model().objects.none(), required=False, widget=forms.CheckboxSelectMultiple
    )
    privado = forms.BooleanField(label=_("Privado"), required=False, help_text=_("Só quem criou e os participantes veem."))

    def __init__(self, *args, membro, compromisso=None, **kwargs):
        if compromisso is not None and not kwargs.get("data") and "initial" not in kwargs:
            kwargs["initial"] = self.inicial(compromisso)
        super().__init__(*args, **kwargs)
        self.membro = membro
        self.fields["participantes"].queryset = (
            get_user_model().objects.filter(participacoes__organizacao_id=membro.organizacao_id).order_by("nome", "email")
        )
        self.fields["participantes"].label_from_instance = lambda usuario: usuario.nome_de_exibicao

    def campos_do_quando(self):
        return [self[nome] for nome in ("data", "hora_inicio", "hora_fim", "data_fim")]

    def outros_campos(self):
        return [self[nome] for nome in ("local", "descricao", "card", "privado")]

    @staticmethod
    def inicial(compromisso):
        inicio = timezone.localtime(compromisso.inicio)
        ultimo = timezone.localtime(compromisso.fim - timedelta(microseconds=1))
        fim = timezone.localtime(compromisso.fim)
        return {
            "titulo": compromisso.titulo,
            "data": inicio.date(),
            "hora_inicio": None if compromisso.dia_inteiro else inicio.time(),
            "hora_fim": None if compromisso.dia_inteiro else fim.time(),
            "data_fim": ultimo.date() if ultimo.date() != inicio.date() else None,
            "local": compromisso.local,
            "descricao": compromisso.descricao,
            "card": compromisso.card.numero if compromisso.card else None,
            "participantes": list(compromisso.participantes.all()),
            "privado": compromisso.privado,
        }

    def clean_card(self):
        numero = self.cleaned_data.get("card")
        if numero is None:
            return None
        card = Card.objects.visiveis_para(self.membro).filter(numero=numero).first()
        if card is None:
            raise forms.ValidationError(_("Nenhum card com esse número."))
        return card

    def clean(self):
        dados = super().clean()
        dia, hora_inicio, hora_fim, ultimo = (dados.get(nome) for nome in ("data", "hora_inicio", "hora_fim", "data_fim"))
        if dia is None:
            return dados
        if ultimo is not None and ultimo < dia:
            self.add_error("data_fim", _("O último dia vem antes do primeiro."))
            return dados
        ultimo = ultimo or dia
        if hora_inicio is None:
            if hora_fim is not None:
                self.add_error("hora_inicio", _("Diga a hora de início, ou deixe as duas vazias para o dia todo."))
                return dados
            dados["inicio"], dados["fim"], dados["dia_inteiro"] = momento(dia), momento(ultimo + timedelta(days=1)), True
            return dados
        inicio = momento(dia, hora_inicio)
        fim = momento(ultimo, hora_fim) if hora_fim is not None else inicio + timedelta(hours=1)
        if fim <= inicio:
            self.add_error("hora_fim", _("O compromisso precisa terminar depois de começar."))
            return dados
        dados["inicio"], dados["fim"], dados["dia_inteiro"] = inicio, fim, False
        return dados


def instancia(form, compromisso):
    """Copies the form's answers onto an event, new or not, without saving it."""
    dados = form.cleaned_data
    for campo in ("titulo", "local", "descricao", "inicio", "fim", "dia_inteiro", "card", "privado"):
        setattr(compromisso, campo, dados[campo])
    return compromisso

