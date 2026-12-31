"""Reading custom field values from the cells of a file someone brings, and telling what type of field a column of the
file would make."""

from decimal import Decimal, InvalidOperation
from functools import partial

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from modulos.importacao import NaoEntendido, normalizar

from .modelos import CampoBase, Tipo

# a column with up to this many different values, each showing up twice on average, becomes a list of choices
MAXIMO_DE_OPCOES = 12
# a column with anything longer than this becomes a long text
TEXTO_CURTO = 200
_endereco = URLValidator(schemes=["http", "https"])


def ler(campo, valor, leitor):
    """The cell as `valores.salvar` takes it for the field."""
    tipo = campo.tipo
    if tipo == Tipo.NUMERO:
        return _numero(valor, leitor)
    if tipo == Tipo.DATA:
        return leitor.data(valor)
    if tipo == Tipo.SIM_NAO:
        return leitor.sim_ou_nao(valor)
    if tipo == Tipo.PESSOA:
        return leitor.pessoa(valor)
    texto = leitor.texto(valor)
    if len(texto) > CampoBase.MAXIMO_DE_LETRAS.get(tipo, CampoBase.MAXIMO_DE_LETRAS[Tipo.PARAGRAFO]):
        raise NaoEntendido
    if tipo == Tipo.LINK:
        try:
            _endereco(texto)
        except ValidationError:
            raise NaoEntendido from None
        return texto
    if campo.tem_opcoes:
        opcoes = {normalizar(opcao.nome): opcao for opcao in campo.opcoes.all()}
        # a choice may have a comma in its name
        nomes = leitor.lista(valor) if tipo == Tipo.VARIAS and normalizar(texto) not in opcoes else [texto]
        try:
            escolhidas = [opcoes[normalizar(nome)] for nome in nomes]
        except KeyError:
            raise NaoEntendido from None
        return escolhidas if tipo == Tipo.VARIAS else escolhidas[0]
    return texto


def _numero(valor, leitor):
    numero = leitor.numero(valor)
    if numero is None:
        return None
    try:
        numero = numero.quantize(Decimal("0.01"))
    except InvalidOperation:
        raise NaoEntendido from None
    if abs(numero) >= Decimal(10) ** 13:
        raise NaoEntendido
    return numero


def ler_novo(valor, leitor):
    """The cell for a field still to be created, which takes anything but a text longer than any field."""
    if len(leitor.texto(valor)) > CampoBase.MAXIMO_DE_LETRAS[Tipo.PARAGRAFO]:
        raise NaoEntendido
    return valor


def tipo_para(valores, leitor):
    def todos(ler):
        try:
            return all(ler(valor) is not None for valor in valores)
        except NaoEntendido:
            return False

    if all(isinstance(valor, bool) for valor in valores):
        return Tipo.SIM_NAO, []
    textos = [leitor.texto(valor) for valor in valores]
    if {normalizar(texto) for texto in textos} <= {"sim", "nao", "yes", "no", "true", "false"}:
        return Tipo.SIM_NAO, []
    if not any(isinstance(valor, int | float) for valor in valores) and todos(leitor.data):
        return Tipo.DATA, []
    # "12 meses" has a number in it, but is not one
    if all(not any(letra.isalpha() for letra in texto.replace("R$", "")) for texto in textos):
        if todos(partial(_numero, leitor=leitor)) and not any(_e_codigo(texto) for texto in textos):
            return Tipo.NUMERO, []
    if all(texto.startswith(("http://", "https://")) and len(texto) <= CampoBase.MAXIMO_DE_LETRAS[Tipo.LINK] for texto in textos):
        try:
            for texto in textos:
                _endereco(texto)
        except ValidationError:
            pass
        else:
            return Tipo.LINK, []
    if any(len(texto) > TEXTO_CURTO or "\n" in texto for texto in textos):
        return Tipo.PARAGRAFO, []
    opcoes = {}
    for texto in textos:
        opcoes.setdefault(normalizar(texto), texto)
    if 2 <= len(opcoes) <= MAXIMO_DE_OPCOES and len(textos) >= 2 * len(opcoes) and max(map(len, textos)) <= 60:
        return Tipo.LISTA, list(opcoes.values())
    return Tipo.TEXTO, []


def _e_codigo(texto):
    """Digits that name something instead of counting it: a phone, a document, a zip code. As numbers they would lose
    their zeros and marks."""
    digitos = "".join(letra for letra in texto if letra.isdigit())
    comeca_com_zero = len(digitos) > 1 and digitos[0] == "0" and texto[:2] not in ("0,", "0.")
    comprido = len(digitos) >= 10 and texto == digitos
    return comeca_com_zero or comprido or any(marca in texto for marca in "()/+") or "-" in texto[1:]
