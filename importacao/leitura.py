"""Reading the files people bring: a spreadsheet (.xlsx or CSV, in whatever encoding and with whatever separator it
came) or a board exported from Trello (JSON). Each becomes the same thing, a `Tabela`."""

import csv
import io
import json
import re
import zipfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time
from decimal import Decimal

from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from trabalho.planilhas import _PROIBIDOS, _coluna

MAXIMO_DE_LINHAS = 5000
MAXIMO_DE_COLUNAS = 100
MAXIMO_NA_CELULA = 20_000
# how much a workbook, which is a zip, may take once open: a small file can hide gigabytes
MAXIMO_ABERTO = 64 * 1024 * 1024
SEPARADORES = ",;\t|"
ERROS_DE_FORMULA = {"#N/A", "#N/D", "#REF!", "#VALUE!", "#VALOR!", "#DIV/0!", "#NAME?", "#NOME?", "#NULL!", "#NUM!", "#NÚM!"}


class ArquivoRecusado(Exception):
    """The file cannot be used. The message tells the person why, and what to do."""


@dataclass
class Tabela:
    origem: str  # "planilha" or "trello"
    cabecalho: list
    linhas: list  # of lists as long as the header, with text, numbers and booleans; dates as ISO text
    numeros: list  # where each row is in the file, to tell the person
    # what a cell cannot hold, by row: tasks, comments, whether the card was archived (Trello)
    extras: list = field(default_factory=list)
    destinos: list = field(default_factory=list)  # where each column goes, when the origin tells
    avisos: list = field(default_factory=list)
    nome: str = ""  # the board's, for the new flow
    colunas: list = field(default_factory=list)  # the board's lists, the empty ones included, in order

    como_json = asdict


def ler(conteudo, nome=""):
    """The file's table. Raises ArquivoRecusado."""
    if not conteudo.strip():
        raise ArquivoRecusado(_("O arquivo está vazio."))
    if conteudo.startswith(b"PK\x03\x04"):
        linhas, avisos = _do_excel(conteudo)
        return _montar(linhas, avisos)
    if conteudo.startswith(b"\xd0\xcf\x11\xe0"):
        raise ArquivoRecusado(_("Este é um arquivo antigo do Excel (.xls). Salve como .xlsx ou CSV e mande de novo."))
    if conteudo.startswith(b"%PDF") or b"\x00" in conteudo[:1000] and not conteudo.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ArquivoRecusado(_("Não deu para ler este arquivo. Mande uma planilha (.xlsx ou CSV) ou o JSON do Trello."))
    texto = _decodificar(conteudo)
    if nome.lower().endswith(".json") or texto.lstrip().startswith("{"):
        return _do_trello(texto)
    return _montar(_do_csv(texto), [])


def _decodificar(conteudo):
    if conteudo.startswith((b"\xff\xfe", b"\xfe\xff")):
        return conteudo.decode("utf-16", errors="replace")
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        # what Excel writes on Windows when asked for a plain CSV
        return conteudo.decode("cp1252", errors="replace")


def _limpo(texto):
    """The text without what the database does not take: control characters and halves of characters."""
    return _PROIBIDOS.sub("", str(texto)).encode("utf-8", "ignore").decode()[:MAXIMO_NA_CELULA]


# Spreadsheets


def _do_csv(texto):
    # Excel's own way to say which separator the file uses
    if texto[:4].casefold() == "sep=" and texto[4:5] in SEPARADORES:
        texto = texto[5:].lstrip("\r\n")

    def linhas(separador, quantas=None):
        leitor = csv.reader(io.StringIO(texto, newline=""), delimiter=separador)
        resultado = []
        for linha in leitor:
            resultado.append(linha)
            if len(resultado) == quantas:
                break
        return resultado

    def quao_bom(separador):
        """How well the separator splits the first rows: how many of them have as many cells as most, and how many
        cells those are."""
        tamanhos = [len(linha) for linha in linhas(separador, 30) if any(linha)]
        comum = max(set(tamanhos), key=lambda tamanho: (tamanhos.count(tamanho), tamanho), default=1)
        return (comum > 1, tamanhos.count(comum), comum)

    try:
        return linhas(max(SEPARADORES, key=quao_bom))
    except csv.Error:
        raise ArquivoRecusado(_("Não deu para ler este CSV. Abra-o numa planilha e salve de novo como .xlsx.")) from None


def _do_excel(conteudo):
    from openpyxl import load_workbook

    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
            if sum(item.file_size for item in pacote.infolist()) > MAXIMO_ABERTO:
                raise ArquivoRecusado(_("A planilha é grande demais. Divida o arquivo em partes."))
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True, keep_links=False)
        abas = []
        for aba in livro.worksheets:
            if aba.sheet_state != "visible":
                continue
            aba.reset_dimensions()  # some programs write them wrong, and rows would be missing
            linhas = []
            for linha in aba.iter_rows(values_only=True, max_col=MAXIMO_DE_COLUNAS + 1):
                linhas.append(linha)
                _conferir_tamanho(len(linhas) - 1)
            if sum(1 for linha in linhas if any(_tem_algo(celula) for celula in linha)) >= 2:
                abas.append((aba.title, linhas))
        livro.close()
    except ArquivoRecusado:
        raise
    except Exception:  # a broken workbook fails in many ways inside the library
        raise ArquivoRecusado(_("Não deu para ler esta planilha. Abra-a, salve de novo como .xlsx e tente outra vez.")) from None
    if not abas:
        raise ArquivoRecusado(_("A planilha está vazia: ela precisa de uma linha com os nomes das colunas e outra com dados."))
    avisos = []
    if len(abas) > 1:
        avisos.append(
            _("O arquivo tem mais de uma aba com dados. Só a primeira, %(aba)s, será usada.") % {"aba": abas[0][0]}
        )
    return abas[0][1], avisos


def _tem_algo(celula):
    return celula is not None and (not isinstance(celula, str) or bool(celula.strip()))


def _conferir_tamanho(linhas):
    if linhas > MAXIMO_DE_LINHAS:
        raise ArquivoRecusado(
            _("O arquivo tem mais de %(maximo)s linhas. Divida-o em partes e importe uma de cada vez.")
            % {"maximo": MAXIMO_DE_LINHAS}
        )


def _celula(valor):
    """The cell as JSON takes it and the readers understand it."""
    if valor is None or isinstance(valor, bool):
        return valor
    if isinstance(valor, datetime):
        return valor.date().isoformat() if valor.time() == time() else valor.isoformat(timespec="seconds")
    if isinstance(valor, date | time):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        valor = float(valor)
    if isinstance(valor, float):
        if valor != valor or valor in (float("inf"), float("-inf")):
            return None
        return int(valor) if valor.is_integer() else valor
    if isinstance(valor, int):
        return valor
    texto = _limpo(valor).replace("\r\n", "\n").strip()
    if texto in ERROS_DE_FORMULA:
        return None
    # a CSV from Cardume, or from other careful programs, quotes what a spreadsheet would run as a formula
    if len(texto) > 1 and texto[0] == "'" and texto[1] in "=+-@":
        texto = texto[1:]
    return texto or None


def _montar(linhas, avisos):
    """The table in the rows: finds the header, drops what is empty and names the columns without a name."""
    linhas = [(numero, [_celula(valor) for valor in linha]) for numero, linha in enumerate(linhas, 1)]
    linhas = [(numero, linha) for numero, linha in linhas if any(valor is not None for valor in linha)]
    # a report often has a title or two above the table: the header is the first row with as many names as it takes
    cheias = [sum(valor is not None for valor in linha) for _numero, linha in linhas[:20]]
    minimo = max(2, max(cheias, default=0) / 2)
    linhas = linhas[next((i for i, quantas in enumerate(cheias) if quantas >= minimo), 0) :]
    if len(linhas) < 2:
        raise ArquivoRecusado(_("A planilha está vazia: ela precisa de uma linha com os nomes das colunas e outra com dados."))
    _conferir_tamanho(len(linhas) - 1)
    largura = max(len(linha) for _numero, linha in linhas)
    linhas = [(numero, linha + [None] * (largura - len(linha))) for numero, linha in linhas]
    nomes, dados = linhas[0][1], linhas[1:]
    usadas = [i for i in range(largura) if any(linha[i] is not None for _numero, linha in dados)]
    if len(usadas) > MAXIMO_DE_COLUNAS:
        raise ArquivoRecusado(_("O arquivo tem mais de %(maximo)s colunas. Tire as que não vai usar.") % {"maximo": MAXIMO_DE_COLUNAS})
    if not usadas:
        raise ArquivoRecusado(_("Não há dados abaixo da linha com os nomes das colunas."))
    return Tabela(
        origem="planilha",
        cabecalho=[
            _nome(nomes[i]) if nomes[i] is not None else _("Coluna %(letra)s") % {"letra": _coluna(i)}
            for i in usadas
        ],
        linhas=[[linha[i] for i in usadas] for _numero, linha in dados],
        numeros=[numero for numero, _linha in dados],
        avisos=avisos,
    )


def _nome(valor):
    return re.sub(r"\s+", " ", _limpo(valor)).strip()[:120]


# Trello


def _do_trello(texto):
    """A board exported from Trello: its lists become the columns, its checklists tasks and its comments comments.
    The attached files stay there, but their links go into the description."""
    try:
        quadro = json.loads(texto)
        if not isinstance(quadro, dict) or not isinstance(quadro.get("cards"), list) or not isinstance(quadro.get("lists"), list):
            raise ValueError
        return _quadro_do_trello(quadro)
    except ArquivoRecusado:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ArquivoRecusado(
            _("Este JSON não é de um quadro do Trello. No Trello, use o menu do quadro: Imprimir, exportar e compartilhar, e Exportar como JSON.")
        ) from None


def _quadro_do_trello(quadro):
    por_ordem = lambda itens: sorted(itens, key=lambda item: item.get("pos") or 0)  # noqa: E731
    listas = {lista["id"]: lista for lista in quadro["lists"]}
    ordem = {lista["id"]: i for i, lista in enumerate(por_ordem(quadro["lists"]))}
    pessoas = {pessoa["id"]: pessoa.get("fullName") or pessoa.get("username") or "" for pessoa in quadro.get("members") or []}
    checklists, comentarios = {}, {}
    for checklist in por_ordem(quadro.get("checklists") or []):
        checklists.setdefault(checklist.get("idCard"), []).append(checklist)
    for acao in quadro.get("actions") or []:
        if acao.get("type") in ("commentCard", "copyCommentCard") and acao.get("data", {}).get("text"):
            comentarios.setdefault(acao["data"].get("card", {}).get("id"), []).append(acao)
    # custom fields come as columns, for the person to say where each goes
    campos = {campo["id"]: campo for campo in quadro.get("customFields") or []}

    cards = sorted(quadro["cards"], key=lambda card: (ordem.get(card.get("idList"), 0), card.get("pos") or 0))
    if not cards:
        raise ArquivoRecusado(_("Este quadro do Trello não tem cards."))
    _conferir_tamanho(len(cards))
    linhas, extras = [], []
    for card in cards:
        lista = listas.get(card.get("idList"), {})
        valores = {item.get("idCustomField"): _campo_do_trello(campos, item) for item in card.get("customFieldItems") or []}
        linhas.append(
            [
                _celula(valor)
                for valor in (
                    card.get("name"),
                    _descricao_do_trello(card),
                    lista.get("name"),
                    ", ".join(etiqueta.get("name") or _cor_do_trello(etiqueta) for etiqueta in card.get("labels") or []),
                    ", ".join(filter(None, (pessoas.get(pk) for pk in card.get("idMembers") or []))),
                    card.get("due"),
                    _("Finalizado") if card.get("dueComplete") else None,
                    *(valores.get(pk) for pk in campos),
                )
            ]
        )
        extras.append(
            {
                "arquivado": bool(card.get("closed") or lista.get("closed")),
                "tarefas": [
                    [_nome(checklist.get("name") or ""), _limpo(item.get("name") or ""), item.get("state") == "complete"]
                    for checklist in checklists.get(card["id"], [])
                    for item in por_ordem(checklist.get("checkItems") or [])
                ],
                "comentarios": [
                    [
                        _nome((acao.get("memberCreator") or {}).get("fullName") or ""),
                        str(acao.get("date") or "")[:10],
                        _limpo(acao["data"]["text"]),
                    ]
                    for acao in sorted(comentarios.get(card["id"], []), key=lambda acao: str(acao.get("date") or ""))
                ],
            }
        )
    destinos = ["titulo", "descricao", "coluna", "tags", "equipe", "prazo", "status"]
    avisos = []
    anexos = sum(1 for card in cards for anexo in card.get("attachments") or [] if anexo.get("isUpload"))
    if anexos:
        avisos.append(
            ngettext(
                "%(n)s arquivo anexado continua no Trello: o card leva só o link dele, na descrição.",
                "%(n)s arquivos anexados continuam no Trello: os cards levam só os links deles, na descrição.",
                anexos,
            )
            % {"n": anexos}
        )
    if len(quadro.get("actions") or []) >= 1000:
        avisos.append(_("O Trello exporta só as 1.000 ações mais recentes do quadro: comentários mais antigos ficam de fora."))
    return Tabela(
        origem="trello",
        cabecalho=[
            _("Título"), _("Descrição"), _("Lista"), _("Etiquetas"), _("Membros"), _("Prazo"), _("Status"),
            *(
                _nome(campo.get("name") or "") or _("Coluna %(letra)s") % {"letra": _coluna(len(destinos) + i)}
                for i, campo in enumerate(campos.values())
            ),
        ],
        linhas=linhas,
        numeros=list(range(1, len(linhas) + 1)),
        extras=extras,
        destinos=destinos + [""] * len(campos),
        avisos=avisos,
        nome=_nome(quadro.get("name") or ""),
        colunas=[_nome(lista.get("name") or "") for lista in por_ordem(quadro["lists"]) if not lista.get("closed")],
    )


def _descricao_do_trello(card):
    partes = [card.get("desc") or ""]
    anexos = [anexo for anexo in card.get("attachments") or [] if anexo.get("url")]
    if anexos:
        partes.append(
            _("Anexos no Trello:") + "\n" + "\n".join(f"- {anexo.get('name') or ''}: {anexo['url']}" for anexo in anexos)
        )
    return "\n\n".join(parte for parte in partes if parte.strip())


def _cor_do_trello(etiqueta):
    """A label without a name goes by its color, as people call it there."""
    cores = {
        "green": _("Verde"), "yellow": _("Amarelo"), "orange": _("Laranja"), "red": _("Vermelho"),
        "purple": _("Roxo"), "blue": _("Azul"), "sky": _("Azul"), "pink": _("Rosa"),
    }  # fmt: skip
    return cores.get(str(etiqueta.get("color") or "").split("_")[0], "")


def _campo_do_trello(campos, item):
    if item.get("idValue"):
        opcoes = campos.get(item.get("idCustomField"), {}).get("options") or []
        return next((o.get("value", {}).get("text") for o in opcoes if o.get("id") == item["idValue"]), None)
    valor = item.get("value") or {}
    if "checked" in valor:
        return valor["checked"] == "true"
    if "number" in valor:
        try:
            return float(valor["number"])
        except (TypeError, ValueError):
            return valor["number"]
    return valor.get("date") or valor.get("text")
