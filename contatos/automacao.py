"""An email to the card's contacts as something the automations do."""

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, gettext_noop

from modulos.automacao import AcaoDeAutomacao, nota, palavras, preencher

from . import servicos

MAXIMO_DE_LETRAS = 5000


class EmailDaAutomacaoForm(forms.Form):
    assunto = forms.CharField(label=gettext_lazy("Assunto"), max_length=200, required=False)
    corpo = forms.CharField(
        label=gettext_lazy("Mensagem"), max_length=MAXIMO_DE_LETRAS, required=False, widget=forms.Textarea(attrs={"rows": 6})
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["corpo"].help_text = _(
            "Vai num e-mail só, em até um minuto, para todos os contatos do card que têm e-mail: cada um vê o endereço "
            "dos outros. No assunto e na mensagem, estas palavras viram o que o card tiver: %(palavras)s."
        ) % {"palavras": palavras()}

    def clean(self):
        dados = super().clean()
        if dados.get("assunto") and not dados.get("corpo") and "corpo" not in self.errors:
            self.add_error("corpo", ValidationError(_("Escreva a mensagem.")))
        if dados.get("corpo") and not dados.get("assunto") and "assunto" not in self.errors:
            self.add_error("assunto", ValidationError(_("Escreva o assunto.")))
        return dados


class EnviarEmail(AcaoDeAutomacao):
    """Keeps {"assunto", "corpo"}, with the words in braces as they were written."""

    titulo = gettext_lazy("E-mail aos contatos")
    resumo = gettext_lazy("escrever aos contatos do card")
    permissao = "contatos.enviar_email"
    no_trabalhador = True

    def formulario(self, fluxo, membro, **opcoes):
        return EmailDaAutomacaoForm(**opcoes)

    def para_guardar(self, form):
        assunto, corpo = form.cleaned_data["assunto"], form.cleaned_data["corpo"]
        return {"assunto": assunto, "corpo": corpo} if assunto and corpo else {}

    def em_palavras(self, acao, fluxo):
        return [_("mandar aos contatos o e-mail “%(assunto)s”") % {"assunto": acao["assunto"]}]

    def fazer(self, acao, card, fluxo):
        contatos = list(card.contatos.exclude(email="").order_by("nome"))
        if not contatos:
            return [nota(gettext_noop("Não mandou o e-mail: nenhum contato do card tem e-mail."))]
        mensagem = servicos.enviar_email(
            card, contatos, preencher(acao["assunto"], card, fluxo), preencher(acao["corpo"], card, fluxo), None
        )
        nomes = ", ".join(contato.nome for contato in contatos)
        return [nota(gettext_noop("Mandou o e-mail “%(assunto)s” a %(contatos)s."), assunto=mensagem.assunto, contatos=nomes)]

    def importar(self, acao, fluxo):
        assunto = " ".join(str(acao.get("assunto") or "").split())[:200]
        corpo = str(acao.get("corpo") or "").strip()[:MAXIMO_DE_LETRAS]
        return {"assunto": assunto, "corpo": corpo} if assunto and corpo else {}


acao = EnviarEmail()
