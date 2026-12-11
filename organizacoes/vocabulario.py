"""An organization's own words for "card" and "flow": a support team calls its cards tickets, a sales team its flows
pipelines. The words go into the interface's texts as they are translated, while the organization's pages are
drawn, so every screen, message and module says them; the people's own content (titles, descriptions, comments) is
never touched.

In Portuguese the interface's sentences treat "card" and "fluxo" as masculine ("o card", "neste fluxo"), so the
words that read well there are masculine too, such as chamado, negócio, candidato, projeto or funil."""

import re
from contextlib import contextmanager

from django.utils.text import capfirst
from django.utils.translation import get_language, trans_real

# the words the interface uses in each language, by key
PADRAO = {
    "pt-br": {"card": "card", "cards": "cards", "fluxo": "fluxo", "fluxos": "fluxos"},
    "en": {"card": "card", "cards": "cards", "fluxo": "flow", "fluxos": "flows"},
}
CHAVES = ("card", "cards", "fluxo", "fluxos")


def trocas(idioma, termos):
    """The (pattern, word) pairs that put the organization's words in place of the interface's, in this language.
    A placeholder such as %(card)s is left alone, and so is any longer word ("Cardume")."""
    padrao = PADRAO.get(idioma, {})
    lista = []
    for chave in CHAVES:
        novo, antigo = (termos or {}).get(chave, "").strip(), padrao.get(chave)
        if novo and antigo and novo != antigo:
            expressao = rf"(?<!%\()\b({re.escape(antigo)}|{re.escape(capfirst(antigo))})\b(?!\)s)"
            lista.append((re.compile(expressao), novo))
    return lista


def trocar(texto, lista):
    for expressao, novo in lista:
        texto = expressao.sub(lambda achado, novo=novo: capfirst(novo) if achado.group(1)[0].isupper() else novo, texto)
    return texto


class Traducao:
    """The active translation, with the organization's words put into what it gives."""

    def __init__(self, base, lista):
        self._base, self._lista = base, lista

    def gettext(self, mensagem):
        return trocar(self._base.gettext(mensagem), self._lista)

    def ngettext(self, singular, plural, numero):
        return trocar(self._base.ngettext(singular, plural, numero), self._lista)

    def __getattr__(self, nome):
        return getattr(self._base, nome)


@contextmanager
def ativar(organizacao):
    """While the organization's page is drawn, the texts say its words in the active language."""
    idioma = (get_language() or "").lower()
    lista = trocas(idioma, (organizacao.vocabulario or {}).get(idioma))
    if not lista:
        yield
        return
    antes = getattr(trans_real._active, "value", None)
    base = antes or trans_real.translation(idioma)
    trans_real._active.value = Traducao(base, lista)
    try:
        yield
    finally:
        if antes is None:
            del trans_real._active.value
        else:
            trans_real._active.value = antes
