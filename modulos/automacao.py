"""What it takes for a module to give the automations something to do (`Modulo.acoes_de_automacao`): filling in custom
fields, sending an email, posting in the client portal. The automations module knows none of them by name: it asks the
registry which ones the flow has, shows their forms in the rule's page and runs them."""

import re

from django.utils.formats import date_format
from django.utils.translation import get_language

from trabalho.models import Vinculo


class AcaoDeAutomacao:
    """An action of a module. The module's `acoes_de_automacao` has the dotted path of an instance of a subclass.

    What a rule keeps about it is a dict ready for JSON, made and read only by these methods; an empty one means the
    rule does not use it.

    - `codigo` tells it apart from the module's other actions; the rules keep it, so it never changes. A module's first
      action goes without one;
    - `titulo` and `resumo` name its group of fields in the rule's page, and say what it is about;
    - `permissao`: the permission it takes to put it in a rule or change it there; the rule then acts as the system;
    - `no_trabalhador`: whether it takes long (sending an email) and has to be left to the worker, so nobody waits
      for it: the whole rule then runs in the worker's next round."""

    codigo = ""
    titulo = ""
    resumo = ""
    permissao = ""
    no_trabalhador = False

    def formulario(self, fluxo, membro, **opcoes):
        """The Django form of the action for rules on this flow, or None when there is nothing to choose (no custom
        fields). `opcoes` go to the form (data, initial, prefix); every field is optional."""
        raise NotImplementedError

    def para_guardar(self, form):
        """What the rule keeps, from the valid form; {} when nothing was filled in."""
        raise NotImplementedError

    def para_formulario(self, acao):
        """The form's initial data, from what the rule keeps."""
        return dict(acao)

    def em_palavras(self, acao, fluxo):
        """What it does, as a list of phrases that start with a verb, for the rule in words."""
        raise NotImplementedError

    def fazer(self, acao, card, fluxo):
        """Does it, as the system (no author, so the timeline credits the automation), and returns notes on what was
        done or why not, made with `nota`. A ValidationError stops the run, which then undoes everything the rule
        did."""
        raise NotImplementedError

    def exportar(self, acao, fluxo):
        """What goes with the rule in a flow template: no ids, no people. {} leaves the action out."""
        return dict(acao)

    def importar(self, acao, fluxo):
        """The action for a rule of this new flow, from what `exportar` gave, checking everything: it may have been
        written by hand. {} leaves it out."""
        raise NotImplementedError


def nota(frase, **valores):
    """A note of a run: `frase` goes in untranslated (gettext_noop), to be shown in each reader's language, and
    `valores`, ready for JSON, fill it."""
    return {"frase": frase, "valores": valores}


# the words a text may have in braces, in each language: any of them works, whatever the language of the page
_PALAVRAS = {
    "card": ("card", "card"),
    "numero": ("número", "number"),
    "fluxo": ("fluxo", "flow"),
    "coluna": ("coluna", "column"),
    "prazo": ("prazo", "due date"),
    "lider": ("líder", "lead"),
}
_POR_ESCRITO = {escrita: chave for chave, escritas in _PALAVRAS.items() for escrita in (chave, *escritas)}


def palavras():
    """The words `preencher` knows, as people write them, for the help of a field: "{card}, {number}, {flow}..."."""
    ingles = (get_language() or "").startswith("en")
    return ", ".join("{%s}" % escritas[ingles] for escritas in _PALAVRAS.values())


def preencher(texto, card, fluxo):
    """The text with the words in braces changed for what the card has; the ones it does not know stay as they are."""
    vinculo = Vinculo.objects.filter(card=card, fluxo=fluxo).select_related("coluna").first()
    valores = {
        "card": card.titulo,
        "numero": f"#{card.numero}",
        "fluxo": fluxo.nome,
        "coluna": vinculo.coluna.nome if vinculo else "",
        "prazo": date_format(card.prazo, "SHORT_DATE_FORMAT") if card.prazo else "",
        "lider": card.lider.nome_de_exibicao if card.lider else "",
    }

    def valor(achado):
        chave = _POR_ESCRITO.get(achado[1].strip().casefold())
        return valores[chave] if chave else achado[0]

    return re.sub(r"\{([^{}\n]{1,20})\}", valor, texto)
