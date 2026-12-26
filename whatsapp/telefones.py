"""Phone numbers: people type them in many ways, and WhatsApp writes them in one of its own, digits only with the
country code. In two countries the same line has two spellings there: Brazilian mobiles with and without the ninth
digit, and Mexican ones with and without a 1 after the country code."""

import re

NONO_DIGITO = re.compile(r"^(55[1-9]{2})(9?)([6-9]\d{7})$")
MEXICO = re.compile(r"^52(1?)(\d{10})$")


def so_digitos(texto):
    return re.sub(r"[^0-9]", "", texto or "")


def completo(telefone, pais):
    """The number a person typed, as WhatsApp writes it, or "" when it cannot be one. Without a "+" (or "00"), it is
    one of the country `pais`."""
    digitos = so_digitos(telefone)
    if (telefone or "").strip().startswith("+"):
        numero = digitos
    elif digitos.startswith("00"):
        numero = digitos[2:]
    elif digitos.startswith(pais) and len(digitos) - len(pais) >= 10:
        numero = digitos  # the country code is there, only the "+" is missing
    else:
        numero = pais + digitos.lstrip("0")
    if numero.startswith("55") and len(numero) not in (12, 13):
        return ""  # a Brazilian number without its area code
    return numero if 10 <= len(numero) <= 15 else ""


def grafias(numero):
    """The ways WhatsApp may write the same number."""
    brasil, mexico = NONO_DIGITO.match(numero), MEXICO.match(numero)
    if brasil:
        ddd, _nove, resto = brasil.groups()
        return {f"{ddd}{resto}", f"{ddd}9{resto}"}
    if mexico:
        return {f"52{mexico[2]}", f"521{mexico[2]}"}
    return {numero} if numero else set()


def legivel(numero):
    """The number as people write and dial it: a Brazilian mobile always with its ninth digit, which WhatsApp leaves
    out of many."""
    celular = NONO_DIGITO.match(numero)
    if celular:
        numero = f"{celular[1]}9{celular[3]}"
    brasil = re.match(r"^55(\d{2})(\d{4,5})(\d{4})$", numero)
    return f"+55 {brasil[1]} {brasil[2]}-{brasil[3]}" if brasil else f"+{numero}"
