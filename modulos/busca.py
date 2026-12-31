"""The organization's one search: the page looks in the core (flows, cards, tasks) and in every module that is on and
has something to find (`Modulo.busca`), and shows what each one found as a group.

Words are matched wherever they are, in any order, without accents or case: "orcamento acme" finds "Orçamento da Acme".
Each word becomes a regular expression that takes every letter with or without accents. Taking the accents out of the
text in the database instead, with `translate`, took dozens of times longer on long descriptions, and `unaccent` would
need an extension."""

import unicodedata
from dataclasses import dataclass, field

from django.db.models import Q

# the longest text worth looking for, anything more being a paste by mistake, and the most words
MAXIMO = 200
MAXIMO_DE_PALAVRAS = 12


def _letras():
    """The letters with accents, with what each is without them."""
    for codigo in range(0xC0, 0x250):
        letra = chr(codigo)
        base = unicodedata.normalize("NFKD", letra)[0]
        if base != letra and base.isascii() and base.isalpha():
            yield letra, base.lower()


# the accents as characters of their own, the way macOS writes them in file names
_SOLTOS = "\u0300-\u036f"
_TROCAS = {ord(letra): base for letra, base in _letras()} | dict.fromkeys(range(0x300, 0x370))
_VARIANTES = {base: base + base.upper() for base in "abcdefghijklmnopqrstuvwxyz"}
for _letra, _base in _letras():
    _VARIANTES[_base] += _letra
_COM_ACENTO_SOLTO = set("aeioucny")


def sem_acentos(texto):
    """The text in lower case and without accents, as a search compares it."""
    return str(texto).translate(_TROCAS).lower()


def palavras(texto):
    """The words to look for: without accents, and none twice."""
    return list(dict.fromkeys(sem_acentos(texto[:MAXIMO]).split()))[:MAXIMO_DE_PALAVRAS]


def _expressao(palavra):
    """A PostgreSQL regular expression for the word, with or without accents and capitals."""
    partes = []
    for letra in palavra:
        if letra in _VARIANTES:
            partes.append(f"[{_VARIANTES[letra]}]" + (f"[{_SOLTOS}]?" if letra in _COM_ACENTO_SOLTO else ""))
        elif letra.isalnum():
            maiuscula = letra.upper()
            partes.append(f"[{letra}{maiuscula}]" if len(maiuscula) == 1 and maiuscula != letra else letra)
        else:
            partes.append("\\" + letra if letra.isascii() else letra)
    return "".join(partes)


def filtro(texto, *campos, tambem=None):
    """The condition for every word of the text to be in one of these fields. With no words, everything matches.
    `tambem` gives one more condition a word may meet, from its regular expression (for `__regex`), such as being in a
    row of another table."""
    condicao = Q()
    for palavra in palavras(texto):
        expressao, em_algum = _expressao(palavra), Q()
        for campo in campos:
            em_algum |= Q(**{f"{campo}__regex": expressao})
        if tambem is not None:
            em_algum |= tambem(expressao)
        condicao &= em_algum
    return condicao


@dataclass(frozen=True)
class Achado:
    """A result: its name and page, a mark beside it (`selo`, a status), where it is (`onde`, with a page of its own in
    `url_de_onde`) and, when what matched is not in the name, the piece of text that did (`trecho`)."""

    titulo: str
    url: str
    selo: str = ""
    onde: str = ""
    url_de_onde: str = ""
    trecho: str = ""


@dataclass(frozen=True)
class Grupo:
    """What one kind of thing has to show: `codigo` tells the groups apart in the page's address."""

    codigo: str
    titulo: str
    achados: list = field(default_factory=list)
    total: int = 0


def grupo(codigo, titulo, consulta, limite, achado):
    """A group with the first `limite` rows of the query, each turned into an `Achado`, and how many there are."""
    linhas = list(consulta[:limite])
    total = len(linhas) if len(linhas) < limite else consulta.count()
    return Grupo(codigo, titulo, [achado(linha) for linha in linhas], total)


def trecho(texto, busca, tamanho=140):
    """The piece of a long text around the first of the words looked for, or nothing if none is there."""
    corrido = " ".join(str(texto).split())
    # letter by letter, so the position is the same in both, even where an accent is a letter of its own
    limpo = "".join(sem_acentos(letra)[:1] or "\0" for letra in corrido)
    achados = [posicao for palavra in palavras(busca) if (posicao := limpo.find(palavra)) >= 0]
    if not achados:
        return ""
    inicio = max(0, min(achados) - tamanho // 3)
    if inicio:
        inicio = corrido.find(" ", inicio, min(achados)) + 1 or inicio
    pedaco = corrido[inicio : inicio + tamanho].rstrip()
    return f"{'…' if inicio else ''}{pedaco}{'…' if inicio + tamanho < len(corrido) else ''}"
