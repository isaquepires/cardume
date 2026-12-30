"""The small copy of a picture that goes on a card's face."""

import io

from PIL import Image, ImageOps

# twice the width of a card on the board, for sharp screens, in the shape every card face uses
TAMANHO = (560, 280)
# only these readers are tried on a file, and only on pictures of a reasonable size: a small file can hold a huge one
FORMATOS = ("PNG", "JPEG", "WEBP")
TIPOS = tuple(f"image/{formato.lower()}" for formato in FORMATOS)
PIXELS_MAXIMOS = 4096 * 4096


def reduzir(conteudo):
    """The middle of the picture in these bytes as a small WebP, or None if it is not one this module reads."""
    try:
        imagem = Image.open(io.BytesIO(conteudo), formats=FORMATOS)
        # a JPEG can be read already reduced, so a phone's photo costs little memory whatever its size
        imagem.draft("RGB", TAMANHO)
        if imagem.width * imagem.height > PIXELS_MAXIMOS:
            return None
        imagem = ImageOps.exif_transpose(imagem)
        # what is transparent shows the card's white
        fundo = Image.new("RGBA", imagem.size, "white")
        fundo.alpha_composite(imagem.convert("RGBA"))
        saida = io.BytesIO()
        ImageOps.fit(fundo.convert("RGB"), TAMANHO, Image.Resampling.LANCZOS).save(saida, "WEBP", quality=80)
        return saida.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None
