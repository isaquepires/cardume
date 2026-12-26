"""SCIM 2.0's messages (RFC 7643 and 7644), as far as directories use them: errors, filters, paths and PATCH.

Only what Cardume uses is kept: a directory sends phone numbers, addresses, managers and even a password, and none of
that is read. Names of attributes and operations are not case-sensitive. Microsoft Entra ID needs some leniency, too:
"True" and "False" as text, and a group's members removed by a list instead of a path."""

import json
import re

from django.utils.translation import gettext as _

USUARIO = "urn:ietf:params:scim:schemas:core:2.0:User"
GRUPO = "urn:ietf:params:scim:schemas:core:2.0:Group"
LISTA = "urn:ietf:params:scim:api:messages:2.0:ListResponse"
ERRO = "urn:ietf:params:scim:api:messages:2.0:Error"

MAXIMO_DE_LETRAS = 255
MAXIMO_DE_EMAILS = 20
# of a filter or path; the longest real ones have two addresses in them
MAXIMO_DO_FILTRO = 1000

TEXTOS = {"username": "userName", "externalid": "externalId", "displayname": "displayName"}
PARTES_DO_NOME = {"formatted": "formatted", "givenname": "givenName", "familyname": "familyName"}
PARTES_DO_EMAIL = {"value": "value", "type": "type", "primary": "primary"}

TERMO = re.compile(
    r"\s*(?P<nome>[A-Za-z$][\w$:.\-]*(?:\[[^\]]*\])?(?:\.[\w$\-]+)?)"
    r"\s+(?P<operador>[A-Za-z]{2})"
    r'\s+(?P<valor>"(?:[^"\\]|\\.)*"|true|false|null|-?\d+(?:\.\d+)?)\s*',
    re.IGNORECASE,
)
E = re.compile(r"and\s+", re.IGNORECASE)
CAMINHO = re.compile(r"(?P<nome>[A-Za-z$][\w$\-]*)(?:\[(?P<filtro>.*)\])?(?:\.(?P<parte>[\w$\-]+))?")


class Erro(Exception):
    """Raised to answer with an error. `tipo` is one of SCIM's `scimType` words, for the errors that have one."""

    def __init__(self, status, mensagem, tipo=""):
        super().__init__(mensagem)
        self.status = status
        self.mensagem = str(mensagem)
        self.tipo = tipo


def invalido(mensagem):
    return Erro(400, mensagem, "invalidValue")


def _obrigatorio(nome):
    return Erro(400, _("%(campo)s não pode ser removido.") % {"campo": TEXTOS.get(nome, nome)}, "mutability")


# Values


def _texto(valor, nome):
    if isinstance(valor, bool) or not isinstance(valor, str | int):
        raise invalido(_("%(campo)s precisa ser um texto.") % {"campo": nome})
    texto = str(valor).strip()
    if len(texto) > MAXIMO_DE_LETRAS or "\x00" in texto:
        raise invalido(_("%(campo)s é longo demais ou tem letras inválidas.") % {"campo": nome})
    return texto


def _booleano(valor, nome):
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, str) and valor.strip().lower() in ("true", "false"):
        return valor.strip().lower() == "true"
    raise invalido(_("%(campo)s precisa ser true ou false.") % {"campo": nome})


# Filters and paths


def sem_esquema(nome):
    """The attribute's name without the core schemas' prefix. One of another schema (the enterprise extension) stays
    whole, and so matches nothing here."""
    for esquema in (USUARIO, GRUPO):
        if nome.lower().startswith(f"{esquema.lower()}:"):
            return nome[len(esquema) + 1 :]
    return nome


def ler_filtro(texto):
    """The filter's terms, as (name in lowercase, value) pairs that must all match. Directories only compare with "eq"
    and join with "and"; the rest of the language is refused."""
    recusa = Erro(400, _('Filtro não aceito. Só há "eq" e "and", como em: userName eq "ana@empresa.com".'), "invalidFilter")
    if len(texto) > MAXIMO_DO_FILTRO:
        raise recusa
    termos, posicao = [], 0
    while True:
        termo = TERMO.match(texto, posicao)
        if termo is None or termo["operador"].lower() != "eq":
            raise recusa
        valor = termo["valor"]
        try:
            valor = json.loads(valor if valor.startswith('"') else valor.lower())
        except ValueError:
            raise recusa from None
        # emails[type eq "work"].value is searched as emails.value
        termos.append((sem_esquema(re.sub(r"\[[^\]]*\]", "", termo["nome"])).lower(), valor))
        posicao = termo.end()
        if posicao == len(texto):
            return termos
        juncao = E.match(texto, posicao)
        if juncao is None:
            raise recusa
        posicao = juncao.end()


def _ler_caminho(texto):
    """(name, terms of the filter in brackets or None, sub-attribute), all names in lowercase; None for an attribute
    of a schema that is not kept."""
    texto = sem_esquema(str(texto).strip())
    if texto.lower().startswith("urn:"):
        return None
    caminho = CAMINHO.fullmatch(texto)
    if caminho is None:
        raise Erro(400, _("Caminho inválido: %(caminho)s") % {"caminho": texto[:200]}, "invalidPath")
    filtro = ler_filtro(caminho["filtro"]) if caminho["filtro"] is not None else None
    return caminho["nome"].lower(), filtro, (caminho["parte"] or "").lower()


def ler_operacoes(corpo):
    """A PATCH's operations, as (add, replace or remove; path or None; value)."""
    operacoes = next((valor for chave, valor in corpo.items() if chave.lower() == "operations"), None)
    if not isinstance(operacoes, list) or not operacoes:
        raise Erro(400, _("Faltam as operações (Operations)."), "invalidSyntax")
    lidas = []
    for item in operacoes:
        item = {str(chave).lower(): valor for chave, valor in item.items()} if isinstance(item, dict) else {}
        operacao = str(item.get("op", "")).lower()
        if operacao not in ("add", "replace", "remove"):
            raise Erro(400, _("Operação desconhecida. Use add, replace ou remove."), "invalidSyntax")
        caminho = item.get("path") or None
        if caminho is None and operacao == "remove":
            raise Erro(400, _("Para remover, diga o caminho (path)."), "noTarget")
        lidas.append((operacao, caminho, item.get("value")))
    return lidas


def _separar(operacoes):
    """Each operation with a path: one without it brings an object, whose keys are the paths."""
    for operacao, caminho, valor in operacoes:
        if caminho is not None:
            yield operacao, caminho, valor
            continue
        if not isinstance(valor, dict):
            raise invalido(_("Sem o caminho (path), o valor precisa ser um objeto."))
        for chave, parte in valor.items():
            if CAMINHO.fullmatch(sem_esquema(chave)):  # other schemas' objects are not kept
                yield operacao, chave, parte


# People


def ler_pessoa(corpo):
    """The attributes kept from a whole person (POST and PUT)."""
    return mudar_pessoa({}, [("replace", None, corpo)])


def mudar_pessoa(dados, operacoes):
    """The person's attributes after the operations, without touching the ones given."""
    dados = {**dados, "name": dict(dados.get("name", {})), "emails": [dict(item) for item in dados.get("emails", [])]}
    for operacao, caminho, valor in _separar(operacoes):
        destino = _ler_caminho(caminho)
        if destino is None:
            continue
        nome, filtro, parte = destino
        if operacao == "remove" and nome in ("username", "active"):
            raise _obrigatorio(nome)
        apagar = operacao == "remove" or valor is None
        if nome in TEXTOS:
            campo = TEXTOS[nome]
            dados[campo] = "" if apagar else _texto(valor, campo)
        elif nome == "active" and not apagar:
            dados["active"] = _booleano(valor, "active")
        elif nome == "name":
            _mudar_nome(dados["name"], apagar, parte, valor)
        elif nome == "emails":
            dados["emails"] = _mudar_emails(dados["emails"], operacao, filtro, parte, valor)
    return {campo: valor for campo, valor in dados.items() if valor not in ("", {}, [])}


def _mudar_nome(partes, apagar, parte, valor):
    if parte:
        mudancas = {parte: None if apagar else valor}
    elif apagar:
        mudancas = dict.fromkeys(PARTES_DO_NOME)
    elif isinstance(valor, dict):
        mudancas = {str(chave).lower(): item for chave, item in valor.items()}
    else:
        raise invalido(_("%(campo)s precisa ser um objeto.") % {"campo": "name"})
    for chave, item in mudancas.items():
        campo = PARTES_DO_NOME.get(chave)
        if campo is None:
            continue
        texto = _texto(item, f"name.{campo}") if item is not None else ""
        if texto:
            partes[campo] = texto
        else:
            partes.pop(campo, None)


def _ler_email(item):
    """The parts kept from an email of the list."""
    if isinstance(item, str):
        item = {"value": item}
    if not isinstance(item, dict):
        raise invalido(_("%(campo)s precisa ser um objeto.") % {"campo": "emails"})
    lido = {}
    for chave, valor in item.items():
        campo = PARTES_DO_EMAIL.get(str(chave).lower())
        if campo and valor is not None:
            nome = f"emails.{campo}"
            lido[campo] = _booleano(valor, nome) if campo == "primary" else _texto(valor, nome)
    return lido


def _combina(item, termos):
    def igual(tem, quer):
        return tem.lower() == quer.lower() if isinstance(tem, str) and isinstance(quer, str) else tem == quer

    return all(igual(item.get(PARTES_DO_EMAIL.get(nome, nome)), valor) for nome, valor in termos)


def _mudar_emails(emails, operacao, filtro, parte, valor):
    if filtro is None and not parte:
        recebidos = [_ler_email(item) for item in (valor if isinstance(valor, list) else [valor]) if item is not None]
        enderecos = {item.get("value", "").lower() for item in recebidos}
        if operacao == "replace":
            emails, mudados = recebidos, []
        else:
            # adding an address that is there changes it; removing without saying which removes all
            ficam = [item for item in emails if item.get("value", "").lower() not in enderecos]
            emails, mudados = ficam if recebidos or operacao == "add" else [], recebidos
            if operacao == "add":
                emails = [*emails, *mudados]
    else:
        mudados = [item for item in emails if _combina(item, filtro or [])]
        apagar = operacao == "remove" or valor is None
        if apagar and not parte:
            emails = [item for item in emails if item not in mudados]
        elif apagar:
            for item in mudados:
                item.pop(PARTES_DO_EMAIL.get(parte), None)
        else:
            novo = _ler_email({parte: valor} if parte else valor)
            if not mudados:
                # Entra ID changes the work address of someone who has none yet
                mudados = [_ler_email(dict(filtro or []))]
                emails = [*emails, *mudados]
            for item in mudados:
                item.update(novo)
    principal = next((item for item in reversed(mudados) if item.get("primary")), None)
    if principal is not None:
        for item in emails:
            if item is not principal:
                item.pop("primary", None)
    emails = [item for item in emails if item.get("value")]
    if len(emails) > MAXIMO_DE_EMAILS:
        raise invalido(_("São e-mails demais para uma pessoa."))
    return emails


# Groups


def ler_grupo(corpo):
    """What is kept from a whole group: displayName, externalId and members, a set of ids."""
    return mudar_grupo({"members": set()}, [("replace", None, corpo)])


def mudar_grupo(dados, operacoes):
    dados = {**dados, "members": set(dados["members"])}
    for operacao, caminho, valor in _separar(operacoes):
        destino = _ler_caminho(caminho)
        if destino is None:
            continue
        nome, filtro, _parte = destino
        if operacao == "remove" and nome == "displayname":
            raise _obrigatorio(nome)
        if nome in ("displayname", "externalid"):
            campo = TEXTOS[nome]
            dados[campo] = "" if operacao == "remove" or valor is None else _texto(valor, campo)
        elif nome == "members":
            ids = {str(quem) for campo, quem in filtro if campo == "value"} if filtro else _ler_ids(valor)
            if operacao == "add":
                dados["members"] |= ids
            elif operacao == "replace":
                dados["members"] = ids
            else:
                dados["members"] = dados["members"] - ids if filtro or valor else set()
    return dados


def _ler_ids(valor):
    if valor is None:
        return set()
    ids = set()
    for item in valor if isinstance(valor, list) else [valor]:
        if isinstance(item, dict):
            item = next((dado for chave, dado in item.items() if str(chave).lower() == "value"), None)
        if item is None:
            raise invalido(_("Cada membro do grupo precisa do id da pessoa em “value”."))
        ids.add(_texto(item, "members.value"))
    return ids
