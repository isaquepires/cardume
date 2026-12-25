from django import forms
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from trabalho.models import Fluxo

from . import destino
from .models import Evento, Webhook


class WebhookForm(forms.ModelForm):
    eventos = forms.MultipleChoiceField(
        label=_("Eventos"), choices=Evento.choices, widget=forms.CheckboxSelectMultiple, initial=Evento.values
    )

    class Meta:
        model = Webhook
        fields = ["nome", "url", "eventos", "fluxo", "ativo"]
        help_texts = {
            "url": _("O endereço do outro sistema que recebe os avisos, começando com https://."),
            "fluxo": _("Só os eventos dos cards deste fluxo. Sem fluxo, os de todos."),
        }

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.organizacao = organizacao
        self.fields["fluxo"].queryset = Fluxo.objects.filter(organizacao=organizacao).filter(
            Q(arquivado=False) | Q(pk=self.instance.fluxo_id)
        )
        self.fields["fluxo"].empty_label = _("Todos os fluxos")
        if self.instance.pk is None:
            del self.fields["ativo"]

    def clean_url(self):
        url = self.cleaned_data["url"].strip()
        try:
            destino.verificar(url)
        except destino.DestinoRecusado as recusa:
            raise forms.ValidationError(str(recusa)) from None
        return url
