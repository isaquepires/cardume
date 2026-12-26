"""Custom fields as places for the columns of an imported file: the flow's own fields, and a new one made from the
column, for whoever may configure the flow."""

from decimal import Decimal, InvalidOperation
from functools import partial

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db.models import prefetch_related_objects
from django.utils.translation import gettext_lazy as _

from modulos.importacao import Destino, NaoEntendido, normalizar

from . import servicos
from .models import Campo

Tipo = Campo.Tipo
# a column with up to this many different values, each showing up twice on average, becomes a list of choices
MAXIMO_DE_OPCOES = 12
# a column with anything longer than this becomes a long text
TEXTO_CURTO = 200
_endereco = URLValidator(schemes=["http", "https"])


def destinos(fluxo, membro):
    campos = fluxo.campos.prefetch_related("opcoes") if fluxo is not None else []
    lugares = [
        Destino(f"campos.{campo.pk}", campo.nome, ler=partial(_ler, campo), gravar=partial(_gravar, campo))
        for campo in campos
    ]
    if membro.pode("fluxos.configurar"):
        lugares.append(
            Destino("campos.novo", _("Campo novo, com o nome da coluna"), varias=True, ler=_ler_novo, gravar=_gravar_novo)
        )
    return lugares


def _ler(campo, valor, leitor):
    """The cell as `servicos.salvar_valores` takes it for the field."""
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
    if len(texto) > Campo.MAXIMO_DE_LETRAS.get(tipo, Campo.MAXIMO_DE_LETRAS[Tipo.PARAGRAFO]):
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


def _gravar(campo, _fluxo, _nome, valores, _leitor, _autor):
    servicos.gravar_em_lote(campo, valores)


def _ler_novo(valor, leitor):
    if len(leitor.texto(valor)) > Campo.MAXIMO_DE_LETRAS[Tipo.PARAGRAFO]:
        raise NaoEntendido
    return valor


def _gravar_novo(fluxo, nome, valores, leitor, autor):
    """Creates the field, of the type all of the column's values fit, and saves them."""
    tipo, opcoes = _tipo_para(list(valores.values()), leitor)
    campo = servicos.criar_campo(fluxo, nome, tipo, opcoes, por=autor)
    prefetch_related_objects([campo], "opcoes")
    servicos.gravar_em_lote(campo, {card: _ler(campo, valor, leitor) for card, valor in valores.items()})


def _tipo_para(valores, leitor):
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
    if all(texto.startswith(("http://", "https://")) and len(texto) <= Campo.MAXIMO_DE_LETRAS[Tipo.LINK] for texto in textos):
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
