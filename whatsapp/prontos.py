"""The message templates Meta approved for the company: the only way to write to someone who has not written in the
last 24 hours. Cardume sends those made of text; the ones with an image on top, a button with a variable or a code
to copy need more than a person types here, and are left out of the list."""

import re

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext as _

from . import grafo

VARIAVEL = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
CAMPOS = "name,status,category,language,components,parameter_format"
POR_PAGINA = 100
PAGINAS = 10
# buttons that need nothing from whoever sends
BOTOES = {"QUICK_REPLY", "URL", "PHONE_NUMBER"}
TAMANHO_DA_VARIAVEL = 500


def variaveis(corpo):
    """The names of the text's variables, each once, in the order Meta wants their values."""
    nomes = list(dict.fromkeys(VARIAVEL.findall(corpo)))
    return sorted(nomes, key=int) if nomes and all(nome.isdigit() for nome in nomes) else nomes


def ler_modelo(dados):
    """A template as Meta describes it, reduced to what sending it takes; None for one Cardume cannot send."""
    if dados.get("status") != "APPROVED" or dados.get("category") == "AUTHENTICATION":
        return None
    modelo = {
        "nome": dados["name"],
        "idioma": dados["language"],
        "nomeados": dados.get("parameter_format") == "NAMED",
        "cabecalho": "",
        "corpo": "",
        "rodape": "",
        "botoes": [],
    }
    for parte in dados.get("components") or []:
        tipo, texto = str(parte.get("type", "")).upper(), parte.get("text") or ""
        if tipo == "BODY":
            modelo["corpo"] = texto
        elif tipo == "FOOTER":
            modelo["rodape"] = texto
        elif tipo == "HEADER" and parte.get("format") == "TEXT" and not VARIAVEL.search(texto):
            modelo["cabecalho"] = texto
        elif tipo == "BUTTONS":
            for botao in parte.get("buttons") or []:
                if botao.get("type") not in BOTOES or VARIAVEL.search(botao.get("url") or ""):
                    return None
                modelo["botoes"].append(botao.get("text") or "")
        else:
            return None
    if not modelo["corpo"]:
        return None
    modelo["variaveis"] = variaveis(modelo["corpo"])
    return modelo


def atualizar(conta):
    """Brings the list of approved templates from Meta. Raises grafo.Recusa."""
    modelos, fora, depois = [], 0, None
    for _pagina in range(PAGINAS):
        parametros = {"fields": CAMPOS, "limit": POR_PAGINA}
        if depois:
            parametros["after"] = depois
        resposta = grafo.pedir(conta, "GET", f"{conta.conta_id}/message_templates", **parametros)
        for dados in resposta.get("data") or []:
            try:
                modelo = ler_modelo(dados)
            except (KeyError, TypeError, AttributeError):
                modelo = None
            if modelo is not None:
                modelos.append(modelo)
            elif isinstance(dados, dict) and dados.get("status") == "APPROVED":
                fora += 1
        paginas = resposta.get("paging") or {}
        depois = (paginas.get("cursors") or {}).get("after") if paginas.get("next") else None
        if not depois:
            break
    conta.modelos = sorted(modelos, key=lambda modelo: (modelo["nome"], modelo["idioma"]))
    conta.modelos_fora = fora
    conta.modelos_em = timezone.now()
    if conta.pk:
        conta.save(update_fields=["modelos", "modelos_fora", "modelos_em"])


def chave(modelo):
    return f"{modelo['nome']}|{modelo['idioma']}"


def obter(conta, procurada):
    return next((modelo for modelo in conta.modelos if chave(modelo) == procurada), None)


def _limpo(valor):
    # Meta refuses line breaks and runs of spaces in a variable
    return " ".join(str(valor or "").replace("\x00", "").split())


def preencher(modelo, valores):
    """(the text the person will read, the components to send) of the template with these values, by variable name."""
    valores = {nome: _limpo(valores.get(nome)) for nome in modelo["variaveis"]}
    if not all(valores.values()):
        raise ValidationError(_("Preencha todos os campos do modelo."))
    if any(len(valor) > TAMANHO_DA_VARIAVEL for valor in valores.values()):
        raise ValidationError(_("Um dos campos do modelo está longo demais."))
    corpo = VARIAVEL.sub(lambda achado: valores[achado[1]], modelo["corpo"])
    texto = "\n\n".join(parte for parte in (modelo["cabecalho"], corpo, modelo["rodape"]) if parte)
    if not valores:
        return texto, []
    parametros = [
        {"type": "text", **({"parameter_name": nome} if modelo["nomeados"] else {}), "text": valor}
        for nome, valor in valores.items()
    ]
    return texto, [{"type": "body", "parameters": parametros}]
