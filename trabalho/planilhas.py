"""Tables people download: the same rows as CSV, for any spreadsheet in the person's language, or as an Excel
workbook (.xlsx) with real numbers and dates, a bold header that stays in place and a filter on each column.

The workbook is written by hand, a handful of XML files in a zip, so Cardume needs no library for it. Cells take
text, whole numbers, decimals (their places say how many digits to show), dates and moments; anything else becomes
text."""

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from xml.sax.saxutils import escape, quoteattr

from django.http import HttpResponse
from django.utils import formats, timezone
from django.utils.text import slugify

FORMATOS = ("csv", "xlsx")

# characters XML 1.0 does not allow, which a pasted text may carry
_PROIBIDOS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
# a text starting with one of these is a formula to a spreadsheet that opens the CSV: it goes in quoted as text
_FORMULA = ("=", "+", "-", "@", "\t", "\r")
_ZERO = date(1899, 12, 30)  # day zero of spreadsheet dates

# cell styles of the workbook, in the order of styles.xml's cellXfs
_CABECALHO, _DATA, _MOMENTO, _UMA_CASA, _DUAS_CASAS = 1, 2, 3, 4, 5


@dataclass
class Planilha:
    nome: str  # the file's name, without the extension
    titulo: str  # the sheet's name in the workbook
    cabecalho: list
    linhas: list = field(default_factory=list)

    def adicionar(self, valores):
        self.linhas.append(list(valores))


def resposta(planilha, formato):
    """The download, as CSV or as an Excel workbook."""
    nome = slugify(planilha.nome) or "planilha"
    if formato == "xlsx":
        conteudo = HttpResponse(
            _xlsx(planilha), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    else:
        conteudo = HttpResponse(_csv(planilha), content_type="text/csv; charset=utf-8")
    conteudo["Content-Disposition"] = f'attachment; filename="{nome}.{"xlsx" if formato == "xlsx" else "csv"}"'
    return conteudo


def _momento(valor):
    return timezone.localtime(valor) if timezone.is_aware(valor) else valor


# CSV


def _no_csv(valor):
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return str(valor)
    if isinstance(valor, Decimal):
        return formats.number_format(valor, max(-valor.as_tuple().exponent, 0))
    if isinstance(valor, datetime):
        return formats.date_format(_momento(valor), "SHORT_DATETIME_FORMAT")
    if isinstance(valor, date):
        return formats.date_format(valor, "SHORT_DATE_FORMAT")
    if isinstance(valor, int | float):
        return str(valor)
    texto = _PROIBIDOS.sub("", str(valor))
    return "'" + texto if texto.startswith(_FORMULA) else texto


def _csv(planilha):
    """With the delimiter spreadsheets in the person's language expect (a semicolon where the comma is the decimal
    separator), and a byte order mark so they open it as UTF-8."""
    delimitador = ";" if formats.get_format("DECIMAL_SEPARATOR") == "," else ","
    saida = io.StringIO()
    saida.write("﻿")
    escritor = csv.writer(saida, delimiter=delimitador)
    escritor.writerow([_no_csv(valor) for valor in planilha.cabecalho])
    for linha in planilha.linhas:
        escritor.writerow([_no_csv(valor) for valor in linha])
    return saida.getvalue()


# Excel


def _coluna(indice):
    """The column's letters: 0 is A, 26 is AA."""
    letras = ""
    indice += 1
    while indice:
        indice, resto = divmod(indice - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


def _texto(valor):
    return escape(_PROIBIDOS.sub("", str(valor)))


def _celula(referencia, valor, estilo=0):
    """A cell's XML and the width its contents take, in characters."""
    if valor is None or valor == "":
        return "", 0
    marca = f' s="{estilo}"' if estilo else ""
    if isinstance(valor, bool):
        valor = str(valor)
    if isinstance(valor, Decimal):
        casas = max(-valor.as_tuple().exponent, 0)
        formato = _DUAS_CASAS if casas >= 2 else _UMA_CASA if casas == 1 else 0
        numero = format(valor, "f")
        return f'<c r="{referencia}"{f' s="{formato}"' if formato else ""}><v>{numero}</v></c>', len(numero)
    if isinstance(valor, datetime):
        momento = _momento(valor).replace(tzinfo=None)
        dias = (momento - datetime(1899, 12, 30)).total_seconds() / 86400
        return f'<c r="{referencia}" s="{_MOMENTO}"><v>{dias:.6f}</v></c>', 16
    if isinstance(valor, date):
        return f'<c r="{referencia}" s="{_DATA}"><v>{(valor - _ZERO).days}</v></c>', 10
    if isinstance(valor, int | float):
        return f'<c r="{referencia}"{marca}><v>{valor}</v></c>', len(str(valor))
    texto = str(valor)
    largura = max((len(parte) for parte in texto.splitlines()), default=0)
    return (
        f'<c r="{referencia}" t="inlineStr"{marca}><is><t xml:space="preserve">{_texto(texto)}</t></is></c>',
        largura,
    )


def _nome_da_aba(titulo):
    """A sheet's name has up to 31 characters and none of : \\ / ? * [ ]."""
    nome = re.sub(r"[:\\/?*\[\]\s]+", " ", _PROIBIDOS.sub("", str(titulo))).strip(" '")[:31].strip(" '")
    return nome or "Planilha"


def _xlsx(planilha):
    colunas = max([len(planilha.cabecalho)] + [len(linha) for linha in planilha.linhas])
    larguras = [0] * colunas
    linhas_xml = []
    for numero, (linha, estilo) in enumerate(
        [(planilha.cabecalho, _CABECALHO)] + [(linha, 0) for linha in planilha.linhas], start=1
    ):
        celulas = []
        for indice, valor in enumerate(linha):
            xml, largura = _celula(f"{_coluna(indice)}{numero}", valor, estilo)
            celulas.append(xml)
            larguras[indice] = max(larguras[indice], largura)
        linhas_xml.append(f'<row r="{numero}">{"".join(celulas)}</row>')
    ultima = f"{_coluna(colunas - 1)}{len(planilha.linhas) + 1}"
    aba = _nome_da_aba(planilha.titulo)
    cols = "".join(
        f'<col min="{indice + 1}" max="{indice + 1}" width="{min(max(largura, 6) + 2, 60)}" customWidth="1"/>'
        for indice, largura in enumerate(larguras)
    )
    folha = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="A1:{ultima}"/>'
        '<sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        "</sheetView></sheetViews>"
        f"<cols>{cols}</cols>"
        f'<sheetData>{"".join(linhas_xml)}</sheetData>'
        f'<autoFilter ref="A1:{ultima}"/>'
        "</worksheet>"
    )
    filtro = f"'{aba.replace("'", "''")}'!$A$1:${_coluna(colunas - 1)}${len(planilha.linhas) + 1}"
    pasta = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name={quoteattr(aba)} sheetId="1" r:id="rId1"/></sheets>'
        '<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'
        f"{escape(filtro)}</definedName></definedNames>"
        "</workbook>"
    )
    arquivos = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>'
            "</Relationships>"
        ),
        "xl/workbook.xml": pasta,
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>"
        ),
        "xl/styles.xml": _ESTILOS,
        "xl/worksheets/sheet1.xml": folha,
    }
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as arquivo:
        for nome, conteudo in arquivos.items():
            arquivo.writestr(nome, conteudo)
    return saida.getvalue()


# 14 and 22 are the spreadsheet's own short date and date with time, which it shows in its user's language
_ESTILOS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="1"><numFmt numFmtId="164" formatCode="0.0"/></numFmts>'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="6">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="14" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="22" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    '<xf numFmtId="2" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
    "</cellXfs>"
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
)
