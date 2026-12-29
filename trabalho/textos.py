"""Simple formatting of the texts people write (descriptions, comments, messages): links become clickable, and the
marks many people already use in chat apps work: *bold*, _italics_, ~struck~, and lists of lines starting with "-" or
"1.". The text is kept as it was typed; this happens when it is shown."""

import re

from django.utils.html import escape
from django.utils.safestring import mark_safe

# what stands for a link while the marks around it are read: characters nobody types, taken out of the text first
ABRE, FECHA = "\ue000", "\ue001"
GUARDADO = re.compile(f"{ABRE}([0-9]+){FECHA}")

LINK = re.compile(
    r"""(?<![\w@/.])(?:https?://|www\.)[^\s<>"*]+|(?<![\w.+/@:-])[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}(?![\w@])""",
    re.IGNORECASE,
)
ITEM = re.compile(r"\s*[-*•]\s+(\S.*)")
NUMERADO = re.compile(r"\s*([0-9]{1,3})[.)]\s+(\S.*)")

# two asterisks before one; none of them reaches across lines, nor into a word (snake_case, 2*3*4)
MARCAS = (
    ("strong", re.compile(r"(?<![^\W_])(?<!\*)\*\*(?=[^\s*])([^*]+)(?<!\s)\*\*(?!\*|[^\W_])")),
    ("strong", re.compile(r"(?<![^\W_])(?<!\*)\*(?=[^\s*])([^*]+)(?<!\s)\*(?!\*|[^\W_])")),
    ("em", re.compile(r"(?<!\w)_(?=[^\s_])([^_]+)(?<!\s)_(?!\w)")),
    ("s", re.compile(r"(?<![^\W_])(?<!~)~(?=[^\s~])([^~]+)(?<!\s)~(?!~|[^\W_])")),
)
ETIQUETA = re.compile(r"<(/?)(\w+)>")


def _separar_link(achado):
    """The link and what comes after it: the sentence's punctuation, or the parenthesis the link is in."""
    fim = len(achado)
    while fim:
        ultimo = achado[fim - 1]
        if ultimo in ".,;:!?'_~" or (ultimo in ")]" and achado[:fim].count(ultimo) > achado[:fim].count("(["[ultimo == "]"])):
            fim -= 1
        else:
            break
    return achado[:fim], achado[fim:]


def _inteiro(trecho):
    """Whether every tag opened in the excerpt closes in it, so that the marks never cross each other."""
    abertas = []
    for fecha, nome in ETIQUETA.findall(trecho):
        if not fecha:
            abertas.append(nome)
        elif not abertas or abertas.pop() != nome:
            return False
    return not abertas


def _linha(texto, links, mencoes):
    def guardar(achado):
        link, resto = _separar_link(achado[0])
        if not re.search(r"\w", link.split("//")[-1].removeprefix("www.")):
            return achado[0]
        endereco = f"mailto:{link}" if "@" in link and "/" not in link else link
        if endereco.lower().startswith("www."):
            endereco = f"https://{endereco}"
        links.append(
            f'<a href="{escape(endereco)}" rel="nofollow noopener noreferrer" target="_blank">{escape(link)}</a>'
        )
        return f"{ABRE}{len(links) - 1}{FECHA}{resto}"

    def marcar(achado):
        links.append(f'<strong class="mencao">{escape(achado[0])}</strong>')
        return f"{ABRE}{len(links) - 1}{FECHA}"

    texto = LINK.sub(guardar, texto)
    if mencoes:
        texto = mencoes.sub(marcar, texto)
    texto = escape(texto)
    for etiqueta, marca in MARCAS:
        texto = marca.sub(lambda m, e=etiqueta: f"<{e}>{m[1]}</{e}>" if _inteiro(m[1]) else m[0], texto)
    return texto


def sem_marcas(texto):
    """The text without the marks of the formatting, for where it cannot show: an email, an excerpt."""
    links = []

    def guardar(achado):
        links.append(achado[0])
        return f"{ABRE}{len(links) - 1}{FECHA}"

    texto = LINK.sub(guardar, texto.replace(ABRE, "").replace(FECHA, ""))
    for _etiqueta, marca in MARCAS:
        texto = marca.sub(r"\1", texto)
    return GUARDADO.sub(lambda m: links[int(m[1])], texto)


def formatar(texto, mencoes=()):
    """The text as safe HTML, in paragraphs and lists. `mencoes` are the names called in it, as written: "@Bia"."""
    texto = (texto or "").replace(ABRE, "").replace(FECHA, "").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    links, blocos, paragrafo = [], [], []
    if mencoes:
        nomes = "|".join(re.escape(nome) for nome in sorted(mencoes, key=len, reverse=True))
        mencoes = re.compile(rf"(?<![^\W_])(?<![@./])(?:{nomes})(?!_?[^\W_])")
    lista = None  # the open list: its tag and its items

    def fechar():
        nonlocal lista
        if paragrafo:
            blocos.append(f"<p>{'<br>'.join(paragrafo)}</p>")
            paragrafo.clear()
        if lista:
            abertura, itens = lista
            blocos.append(f"<{abertura}>{''.join(f'<li>{item}</li>' for item in itens)}</{abertura[:2]}>")
            lista = None

    for linha in texto.split("\n"):
        item, numerado = ITEM.fullmatch(linha), NUMERADO.fullmatch(linha)
        if item or numerado:
            etiqueta = "ul" if item else "ol"
            if lista is None or lista[0][:2] != etiqueta:
                fechar()
                inicio = "" if item or numerado[1] == "1" else f' start="{int(numerado[1])}"'
                lista = (etiqueta + inicio, [])
            lista[1].append(_linha(item[1] if item else numerado[2], links, mencoes))
        elif linha.strip():
            if lista:
                fechar()
            paragrafo.append(_linha(linha.rstrip(), links, mencoes))
        else:
            fechar()
    fechar()
    return mark_safe(GUARDADO.sub(lambda m: links[int(m[1])], "".join(blocos)))
