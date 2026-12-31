"""What it takes to bring data in from files made by people and other tools: reading a cell as a date, a number, a
person or a yes, whatever way it was written, and the places a file's column may go to (`Destino`). The import module
uses it, and so do the modules that take columns for themselves (`Modulo.destinos_de_importacao`)."""

import re
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.utils import formats, timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.translation import get_language
from django.utils.translation import gettext as _


class NaoEntendido(Exception):
    """The cell has something, but not what its destination takes. The message says what, for the person to see."""


@dataclass(frozen=True)
class Destino:
    """A place a file's column may go to.

    - `codigo`: short and unique; a module's start with the module's code (`campos.12`);
    - `nomes`: other names people give such a column, to match it by itself;
    - `varias`: whether several columns may go to it.

    A module's destination also says how to read a cell and how to save what was read:

    - `ler(valor, leitor)` returns the value to save (None for nothing) or raises `NaoEntendido`; `leitor` is a
      `Leitor`;
    - `gravar(onde, nome, valores, leitor, autor)` saves {card: value}, in few queries, for the column called `nome`
      in the file; `onde` is the cards' flow. The cards have just been created, and their timeline already says where
      they came from. What an `Importador` brings is saved the same way, with the organization as `onde`."""

    codigo: str
    titulo: str
    nomes: tuple[str, ...] = ()
    varias: bool = False
    ler: Callable | None = field(default=None, compare=False)
    gravar: Callable | None = field(default=None, compare=False)


def normalizar(texto):
    """The text without accents, case, punctuation or extra spaces, to compare names written in different ways."""
    sem_acentos = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acentos.casefold()).split()) or str(texto).strip().casefold()


SIM = {"sim", "s", "yes", "y", "true", "verdadeiro", "1", "x", "ok"}
NAO = {"nao", "n", "no", "false", "falso", "0"}
# the first three letters are enough to tell the months apart, in Portuguese and in English
_MESES = {
    nome: numero
    for numero, nomes in enumerate(
        ("jan", "fev feb", "mar", "abr apr", "mai may", "jun", "jul", "ago aug", "set sep", "out oct", "nov", "dez dec"), 1
    )
    for nome in nomes.split()
}
_COM_BARRAS = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)")
_ISO = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_POR_EXTENSO = re.compile(r"[^\W\d_]+|\d+")
_EMAIL = re.compile(r"[^\s<>(),;:\"]+@[^\s<>(),;:\"]+\.[^\s<>(),;:\"]+")
# a number that a spreadsheet would show as a date from 1954 to 2119
_DIAS_DE_PLANILHA = range(20000, 80000)


def tem_barras(valor):
    """Whether the cell is a date whose day and month can be told apart only by knowing which one comes first."""
    return isinstance(valor, str) and bool(_COM_BARRAS.match(valor.strip()))


def ordem_das_datas(valores):
    """Whether dates such as 03/04/2026 start with the day ("dmy") or the month ("mdy"), from the ones that leave no
    doubt; when all of them do, the way of the current language."""
    dia_primeiro = mes_primeiro = 0
    for valor in valores:
        achado = _COM_BARRAS.match(valor.strip()) if isinstance(valor, str) else None
        if achado:
            dia_primeiro += int(achado[1]) > 12
            mes_primeiro += int(achado[2]) > 12
    if dia_primeiro != mes_primeiro:
        return "dmy" if dia_primeiro > mes_primeiro else "mdy"
    return "mdy" if (get_language() or "").startswith("en") else "dmy"


def _data(ano, mes, dia):
    ano = int(ano)
    try:
        return date(ano + 2000 if ano < 100 else ano, int(mes), int(dia))
    except ValueError:
        raise NaoEntendido from None


class Leitor:
    """Reads the cells of one file for one organization: knows its people and the order of the file's dates."""

    def __init__(self, pessoas=(), ordem="dmy"):
        self.ordem = ordem
        self._por_email = {pessoa.email.casefold(): pessoa for pessoa in pessoas}
        por_nome = {}
        for pessoa in pessoas:
            if pessoa.nome.strip():
                por_nome.setdefault(normalizar(pessoa.nome), []).append(pessoa)
        # two people with the same name: the name does not tell which
        self._por_nome = {nome: lista[0] for nome, lista in por_nome.items() if len(lista) == 1}

    @staticmethod
    def texto(valor):
        if valor is None:
            return ""
        if isinstance(valor, bool):
            return "true" if valor else "false"
        return str(valor).strip()

    def lista(self, valor):
        """The items of a cell with several: separated by commas, semicolons, bars or lines."""
        return [item.strip() for item in re.split(r"[,;|\n]", self.texto(valor)) if item.strip()]

    def linhas(self, valor):
        return [linha.strip(" \t-*•") for linha in self.texto(valor).splitlines() if linha.strip(" \t-*•")]

    def data(self, valor):
        if valor is None or valor == "":
            return None
        if isinstance(valor, int | float) and not isinstance(valor, bool):
            if int(valor) in _DIAS_DE_PLANILHA:
                return date(1899, 12, 30) + timedelta(days=int(valor))
            raise NaoEntendido
        texto = self.texto(valor)
        if achado := _ISO.match(texto):
            if "T" in texto or "+" in texto:
                try:
                    momento = datetime.fromisoformat(texto)
                except ValueError:
                    momento = None
                if momento is not None and momento.tzinfo is not None:
                    return timezone.localtime(momento).date()
            return _data(*achado.groups())
        if achado := _COM_BARRAS.match(texto):
            primeiro, segundo, ano = achado.groups()
            return _data(ano, segundo, primeiro) if self.ordem == "dmy" else _data(ano, primeiro, segundo)
        # "12 de março de 2026", "Mar 12, 2026", "12/mar/26"
        partes = _POR_EXTENSO.findall(texto)
        mes = next((_MESES[normalizar(p)[:3]] for p in partes if normalizar(p)[:3] in _MESES), None)
        numeros = [p for p in partes if p.isdigit()]
        if mes and len(numeros) >= 2:
            dia, ano = numeros[:2] if len(numeros[0]) < 4 else (numeros[1], numeros[0])
            return _data(ano, mes, dia)
        raise NaoEntendido

    def numero(self, valor):
        """The number in the cell, with its currency or thousand separators left out. When only one separator shows,
        it is the thousands' only if it comes more than once, or if it is the current language's and three digits
        follow."""
        if valor is None or valor == "":
            return None
        if isinstance(valor, bool):
            raise NaoEntendido
        if isinstance(valor, int | float):
            return Decimal(str(valor))
        texto = re.sub(r"[^\d.,\-]", "", self.texto(valor))
        ponto, virgula = texto.rfind("."), texto.rfind(",")
        if ponto >= 0 and virgula >= 0:
            decimal, milhar = (".", ",") if ponto > virgula else (",", ".")
            texto = texto.replace(milhar, "").replace(decimal, ".")
        elif ponto >= 0 or virgula >= 0:
            separador = "." if ponto >= 0 else ","
            do_idioma = "," if (get_language() or "").startswith("en") else "."
            tres_digitos = len(texto) - texto.rfind(separador) == 4 and texto.split(separador)[0].strip("-") != "0"
            if texto.count(separador) > 1 or (tres_digitos and separador == do_idioma):
                texto = texto.replace(separador, "")
            else:
                texto = texto.replace(separador, ".")
        try:
            return Decimal(texto)
        except InvalidOperation:
            raise NaoEntendido from None

    def sim_ou_nao(self, valor):
        if valor is None or valor == "":
            return None
        texto = normalizar(self.texto(valor))
        if texto in SIM:
            return True
        if texto in NAO:
            return False
        raise NaoEntendido

    def pessoa(self, valor):
        """The person of the organization with the email or the full name in the cell."""
        texto = self.texto(valor)
        if not texto:
            return None
        email = _EMAIL.search(texto)
        pessoa = self._por_email.get(email[0].casefold()) if email else None
        nome = normalizar(texto.replace(email[0], "") if email else texto)
        pessoa = pessoa or self._por_nome.get(nome)
        if pessoa is None:
            raise NaoEntendido
        return pessoa


# the way the reader leaves dates and moments
_MOMENTO_ISO = re.compile(r"\d{4}-\d\d-\d\d(T\d\d:\d\d\S*)?$")


def mostrar(valor):
    """The cell as people read it."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return _("Sim") if valor else _("Não")
    if isinstance(valor, float):
        return formats.localize(valor)
    if isinstance(valor, str) and _MOMENTO_ISO.match(valor):
        try:
            momento = parse_date(valor) or parse_datetime(valor)
        except ValueError:
            momento = None
        if isinstance(momento, datetime):
            momento = timezone.localtime(momento) if timezone.is_aware(momento) else momento
            return formats.date_format(momento, "SHORT_DATETIME_FORMAT")
        return formats.date_format(momento, "SHORT_DATE_FORMAT") if momento else valor
    return str(valor)


@dataclass
class Problema:
    """Values of one of the file's columns that its place does not take, and that go into a text of its own (the card's
    description, the contact's notes)."""

    cabecalho: str
    explicacao: str
    valores: Counter = field(default_factory=Counter)

    @property
    def total(self):
        return sum(self.valores.values())

    @property
    def exemplos(self):
        return [valor for valor, _quantos in self.valores.most_common(5)]


def casar_colunas(cabecalho, destinos, escolhidos=None, aceita=lambda destino, indice: True):
    """Where each of the file's columns seems to go, from their names: first the ones called just like a place (a
    custom field called "Etapa" is that field), then by the other names people use. Returns the places' codes, one per
    column, with "" for the ones left out; `escolhidos` are the ones already settled."""
    escolhidos = list(escolhidos or [""] * len(cabecalho))
    nomes = [normalizar(nome) for nome in cabecalho]

    def casar(destino, candidatos):
        for candidato in candidatos:
            for i, nome in enumerate(nomes):
                livre = not escolhidos[i] and (destino.varias or destino.codigo not in escolhidos)
                if nome == candidato and livre and aceita(destino, i):
                    escolhidos[i] = destino.codigo

    for destino in destinos:
        casar(destino, [normalizar(destino.titulo)])
    for destino in destinos:
        casar(destino, destino.nomes)
    return escolhidos


@dataclass
class Previa:
    """What an `Importador` will create and what the person needs to know first, for the check page. The importer may
    keep here what it needs to create it."""

    total: int = 0
    colunas: tuple[str, ...] = ()  # the titles of the sample's columns
    amostra: list = field(default_factory=list)  # the first items, as rows of texts
    resumo: list = field(default_factory=list)  # what else comes with them ("New companies: ...")
    avisos: list = field(default_factory=list)  # what stays out, and why
    problemas: list = field(default_factory=list)  # `Problema`s


@dataclass(frozen=True)
class Opcao:
    """A choice the check page offers about the whole file, as a list of `(value, label)` pairs."""

    codigo: str
    titulo: str
    valores: tuple[tuple[str, str], ...]


class Importador:
    """Something besides cards that files can bring, given by the module it belongs to (`Modulo.importador`). The import
    module receives the file, keeps it as a draft, matches its columns, shows the check page and remembers what was
    created, so that it can be undone; the importer says what the rows become.

    - `titulo`: what it brings ("Contatos"), `ajuda`: what the file should have, `dicas`: how to get one, as
      `(where, how)` pairs;
    - `obrigatorio`: the code of the place no file can do without, `falta`: what to say when no column goes there;
    - `opcoes`: `Opcao`s about the whole file;
    - `ficam`: what undoing the import leaves behind;
    - `feita` and `desfeita`: the audit log's actions, registered by the module, with `arquivo` and `n`."""

    titulo = ""
    ajuda = ""
    dicas = ()
    obrigatorio = ""
    falta = ""
    ficam = ""
    opcoes = ()
    feita = ""
    desfeita = ""

    def pode(self, membro):
        """Whether the member may create these, besides having the permission to import."""
        raise NotImplementedError

    def destinos(self, membro):
        """The places a column may go to, as (title, `Destino`s) pairs."""
        raise NotImplementedError

    def sugerir(self, cabecalho, linhas, membro):
        """Where the columns seem to go, and the choices for `opcoes`."""
        destinos = [destino for _titulo, lista in self.destinos(membro) for destino in lista]
        return casar_colunas(cabecalho, destinos), {opcao.codigo: opcao.valores[0][0] for opcao in self.opcoes}

    def planejar(self, arquivo, opcoes, membro):
        """The `Previa` for the file's rows. `arquivo` has `cabecalho`, `linhas` (lists of cells), `numeros` (where
        each row is in the file), `destinos` ({column index: Destino}) and `leitor`."""
        raise NotImplementedError

    def gravar(self, previa, arquivo, membro):
        """Creates what the plan says and returns the ids of what it created."""
        raise NotImplementedError

    def sem_uso(self, organizacao, ids, desde):
        """Of the ones created, the ids of those that nobody changed or used since that moment."""
        raise NotImplementedError

    def apagar(self, organizacao, ids):
        raise NotImplementedError

    def contar(self, n):
        """The amount in words: "3 contatos"."""
        raise NotImplementedError

    def endereco(self, organizacao):
        """Where the created ones are."""
        raise NotImplementedError
