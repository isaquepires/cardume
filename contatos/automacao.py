"""What the automations do with contacts: emailing the card's, and putting one on the card."""

from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy, gettext_noop

from modulos.automacao import AcaoDeAutomacao, nota, palavras, preencher

from . import servicos
from .models import Contato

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


class ContatoDaAutomacaoForm(forms.Form):
    contato = forms.ModelChoiceField(
        label=gettext_lazy("Pôr no card o contato"), queryset=Contato.objects.none(), required=False, empty_label="—",
        help_text=gettext_lazy("O contato que participa de todos os cards que chegam aqui, como o cliente deste fluxo ou um fornecedor."),
    )

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["contato"].queryset = Contato.objects.filter(organizacao=organizacao).select_related("empresa")
        self.fields["contato"].label_from_instance = lambda c: f"{c.nome} ({c.empresa.nome})" if c.empresa else c.nome


class LigarContato(AcaoDeAutomacao):
    """Keeps {"contato": id}. It does not go in flow templates: a contact is someone's personal data."""

    codigo = "ligar"
    titulo = gettext_lazy("Contato do card")
    resumo = gettext_lazy("ligar um contato ao card")
    permissao = "contatos.ver"

    def formulario(self, fluxo, membro, **opcoes):
        if not Contato.objects.filter(organizacao=fluxo.organizacao_id).exists():
            return None
        return ContatoDaAutomacaoForm(organizacao=fluxo.organizacao, **opcoes)

    def para_guardar(self, form):
        contato = form.cleaned_data["contato"]
        return {"contato": contato.pk} if contato else {}

    def _contato(self, acao, fluxo):
        return Contato.objects.filter(organizacao=fluxo.organizacao_id, pk=acao["contato"]).first()

    def em_palavras(self, acao, fluxo):
        contato = self._contato(acao, fluxo)
        return [_("pôr no card o contato %(contato)s") % {"contato": contato.nome if contato else _("(contato apagado)")}]

    def fazer(self, acao, card, fluxo):
        contato = self._contato(acao, fluxo)
        if contato is None:
            return [nota(gettext_noop("O contato que ia para o card já não existe."))]
        if card.contatos.filter(pk=contato.pk).exists():
            return [nota(gettext_noop("O card já tinha o contato %(contato)s."), contato=contato.nome)]
        servicos.vincular(card, contato, None)
        return [nota(gettext_noop("Pôs no card o contato %(contato)s."), contato=contato.nome)]

    def exportar(self, acao, fluxo):
        return {}

    def importar(self, acao, fluxo):
        return {}


enviar_email = EnviarEmail()
ligar = LigarContato()
