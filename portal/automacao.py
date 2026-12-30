"""A message in the client portal as something the automations do."""

from django import forms
from django.utils.text import Truncator
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, gettext_noop

from modulos.automacao import AcaoDeAutomacao, nota, palavras, preencher

from . import servicos
from .models import Publicacao

MAXIMO_DE_LETRAS = 5000


class RecadoDaAutomacaoForm(forms.Form):
    texto = forms.CharField(
        label=gettext_lazy("Mensagem no portal"), max_length=MAXIMO_DE_LETRAS, required=False,
        widget=forms.Textarea(attrs={"rows": 4}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["texto"].help_text = _(
            "Os contatos que veem o card no portal recebem a mensagem em nome da organização. Estas palavras viram o "
            "que o card tiver: %(palavras)s."
        ) % {"palavras": palavras()}


class EscreverNoPortal(AcaoDeAutomacao):
    """Keeps {"texto"}, with the words in braces as they were written."""

    titulo = gettext_lazy("Portal do cliente")
    resumo = gettext_lazy("escrever a quem acompanha o card")
    permissao = "portal.publicar"

    def formulario(self, fluxo, membro, **opcoes):
        return RecadoDaAutomacaoForm(**opcoes)

    def para_guardar(self, form):
        return {"texto": form.cleaned_data["texto"]} if form.cleaned_data["texto"] else {}

    def em_palavras(self, acao, fluxo):
        return [_("escrever no portal do cliente: “%(texto)s”") % {"texto": Truncator(" ".join(acao["texto"].split())).chars(60)}]

    def fazer(self, acao, card, fluxo):
        if not Publicacao.objects.filter(card=card, no_ar=True).exists():
            return [nota(gettext_noop("Não escreveu no portal do cliente: o card não está lá."))]
        servicos.escrever(card, None, preencher(acao["texto"], card, fluxo))
        return [nota(gettext_noop("Escreveu no portal do cliente."))]

    def importar(self, acao, fluxo):
        texto = str(acao.get("texto") or "").strip()[:MAXIMO_DE_LETRAS]
        return {"texto": texto} if texto else {}


acao = EscreverNoPortal()
