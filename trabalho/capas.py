"""What the card faces on the board show besides the card itself: the color signals (trabalho/cores.py) and the
lines the organization's modules add under the tags (see `modulos.Detalhe`)."""

from modulos.registro import detalhes_da_capa

from . import cores


def preparar(organizacao, vinculos):
    """Paints the flow links (see `cores.pintar`) and sets on each one `detalhes`, its modules' lines in the order
    they came."""
    vinculos = cores.pintar(organizacao, vinculos)
    detalhes = {vinculo.pk: [] for vinculo in vinculos}
    for vinculo, detalhe in detalhes_da_capa(organizacao, vinculos):
        detalhes[vinculo.pk].append(detalhe)
    for vinculo in vinculos:
        vinculo.detalhes = detalhes[vinculo.pk]
    return vinculos
