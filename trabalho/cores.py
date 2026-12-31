"""The color signals on the card faces of the board: the core's own (an overdue card, a card over its column's expected
time) and the ones the organization's modules add (see `modulos.SinalDeCor`)."""

from itertools import chain

from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from modulos import AMARELO, VERMELHO, SinalDeCor
from modulos.registro import sinais_de_cor

from .models import Card

FORCA = {AMARELO: 1, VERMELHO: 2}


def do_nucleo(vinculos):
    hoje = timezone.localdate()
    for vinculo in vinculos:
        card = vinculo.card
        if not card.aberto:
            continue
        if card.prazo is not None and card.prazo < hoje:
            texto = _("Atrasado, %(data)s") % {"data": date_format(card.prazo, "MONTH_DAY_FORMAT")}
            yield vinculo, SinalDeCor("prazo", VERMELHO, texto, _("Passou do prazo"))
        # a card waiting for somebody is not late in its column
        if vinculo.tempo_estourado and card.status == Card.Status.ATIVO:
            yield vinculo, SinalDeCor("coluna", AMARELO, _("Tempo estourado"), _("Passou do tempo previsto para a coluna"))


def pintar(organizacao, vinculos):
    """Sets on each flow link `sinal_do_prazo` (the signal about the due date, if any), `sinais_de_cor` (the
    strongest signal of each other key, in the order they came) and `cor` (the strongest color, or "")."""
    vinculos = list(vinculos)
    por_vinculo = {vinculo.pk: {} for vinculo in vinculos}
    for vinculo, sinal in chain(do_nucleo(vinculos), sinais_de_cor(organizacao, vinculos)):
        sinais = por_vinculo[vinculo.pk]
        atual = sinais.get(sinal.chave)
        if atual is None or FORCA.get(sinal.cor, 0) > FORCA.get(atual.cor, 0):
            sinais[sinal.chave] = sinal
    for vinculo in vinculos:
        sinais = por_vinculo[vinculo.pk]
        vinculo.sinal_do_prazo = sinais.pop("prazo", None)
        vinculo.sinais_de_cor = list(sinais.values())
        todos = [*vinculo.sinais_de_cor, *filter(None, [vinculo.sinal_do_prazo])]
        vinculo.cor = max((sinal.cor for sinal in todos), key=lambda cor: FORCA.get(cor, 0), default="")
    return vinculos
