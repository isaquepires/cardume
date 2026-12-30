"""What the card faces on the board show besides the card itself: the color signals (trabalho/cores.py) and the
lines and pictures the organization's modules add (see `modulos.Modulo`)."""

from modulos.registro import detalhes_da_capa, imagens_da_capa

from . import cores

# how many people a card face shows; the others are only counted
PESSOAS_NA_CAPA = 4


def preparar(organizacao, vinculos, membro):
    """Paints the flow links (see `cores.pintar`) and sets on each one `detalhes`, the modules' lines the member may
    see, in the order they came; `imagem`, the address of the picture on top; `pessoas`, the card's lead first and
    then its team, up to a few; and `outras_pessoas`, how many were left out."""
    vinculos = cores.pintar(organizacao, vinculos)
    detalhes = {vinculo.pk: [] for vinculo in vinculos}
    for vinculo, detalhe in detalhes_da_capa(organizacao, vinculos):
        if not detalhe.permissao or membro.pode(detalhe.permissao):
            detalhes[vinculo.pk].append(detalhe)
    imagens = {vinculo.pk: endereco for vinculo, endereco in imagens_da_capa(organizacao, vinculos)}
    for vinculo in vinculos:
        vinculo.detalhes, vinculo.imagem = detalhes[vinculo.pk], imagens.get(vinculo.pk, "")
        card = vinculo.card
        pessoas = [pessoa for pessoa in card.equipe.all() if pessoa.pk != card.lider_id]
        if card.lider is not None:
            pessoas.insert(0, card.lider)
        # when just one would be left out, there is room for it in the place of the "+1"
        mostrar = PESSOAS_NA_CAPA if len(pessoas) != PESSOAS_NA_CAPA + 1 else PESSOAS_NA_CAPA + 1
        vinculo.pessoas, vinculo.outras_pessoas = pessoas[:mostrar], len(pessoas[mostrar:])
    return vinculos
