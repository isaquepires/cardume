"""The calendar in the iCalendar format (RFC 5545), for apps that subscribe to an address: Google Calendar, Outlook,
a phone's calendar. Written by hand: it is a few lines of text, not worth a dependency."""

from datetime import UTC

from django.utils import timezone


def _texto(valor):
    return (
        str(valor).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")
    )


def _dobrar(linha):
    """Lines of at most 75 bytes, the next ones starting with a space, without cutting a character in half."""
    partes, atual = [], ""
    for caractere in linha:
        limite = 75 if not partes else 74
        if len((atual + caractere).encode()) > limite:
            partes.append(atual)
            atual = ""
        atual += caractere
    partes.append(atual)
    return "\r\n ".join(partes)


def _utc(momento):
    return momento.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _dia(dia):
    return dia.strftime("%Y%m%d")


def calendario(nome, eventos, dominio):
    """`eventos` are dicts with uid, titulo, url and either inicio and fim (moments) or dia and ate (days, `ate`
    exclusive), plus descricao and local when there are."""
    agora = _utc(timezone.now())
    linhas = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Cardume//Agenda//PT",
        "CALSCALE:GREGORIAN",
        f"X-WR-CALNAME:{_texto(nome)}",
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
    ]
    for evento in eventos:
        linhas += ["BEGIN:VEVENT", f"UID:{evento['uid']}@{dominio}", f"DTSTAMP:{agora}"]
        if "dia" in evento:
            linhas += [f"DTSTART;VALUE=DATE:{_dia(evento['dia'])}", f"DTEND;VALUE=DATE:{_dia(evento['ate'])}"]
        else:
            linhas += [f"DTSTART:{_utc(evento['inicio'])}", f"DTEND:{_utc(evento['fim'])}"]
        linhas.append(f"SUMMARY:{_texto(evento['titulo'])}")
        for chave, campo in (("descricao", "DESCRIPTION"), ("local", "LOCATION")):
            if evento.get(chave):
                linhas.append(f"{campo}:{_texto(evento[chave])}")
        linhas += [f"URL:{evento['url']}", "END:VEVENT"]
    linhas.append("END:VCALENDAR")
    return "\r\n".join(_dobrar(linha) for linha in linhas) + "\r\n"

