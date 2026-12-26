"""What it takes to bring data in from files made by people and other tools: reading a cell as a date, a number, a
person or a yes, whatever way it was written, and the places a file's column may go to (`Destino`). The import module
uses it, and so do the modules that take columns for themselves (`Modulo.destinos_de_importacao`)."""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.utils import timezone
from django.utils.translation import get_language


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
    - `gravar(fluxo, nome, valores, leitor, autor)` saves {card: value}, in few queries, for the column called `nome`
      in the file; the cards have just been created, and their timeline already says where they came from."""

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
