"""The app's icons, drawn in the sizes the phones ask for: from the image the organization uploaded for it, from its
logo when that is close to a square, or else from its initials on its color."""

import io
import unicodedata

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _
from PIL import Image, ImageDraw, ImageFont, ImageOps

# what each address may ask for: Android and desktops use 192 and 512, iPhones 180
LADOS = (180, 192, 512)
LADO_GUARDADO = 512
LADO_MINIMO = 180
TAMANHO_MAXIMO = 2 * 1024 * 1024
# only these readers are tried on a file, and only on pictures of a reasonable size: a small file can hold a huge one
FORMATOS = ("PNG", "JPEG", "WEBP")
PIXELS_MAXIMOS = 4096 * 4096
# how far from a square a picture may be (wider side over the narrower one)
QUASE_QUADRADO = 1.5
# Android cuts a "maskable" icon to a circle or another shape: only the middle of it is sure to show
MIOLO = 0.72
BRANCO = (255, 255, 255)


def abrir(conteudo):
    """The picture in these bytes, as RGBA, or None if it is not one this module reads."""
    try:
        imagem = Image.open(io.BytesIO(conteudo), formats=FORMATOS)
        if imagem.width * imagem.height > PIXELS_MAXIMOS:
            return None
        return ImageOps.exif_transpose(imagem).convert("RGBA")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return None


def preparar(arquivo):
    """The uploaded icon as the square PNG the module keeps, or ValidationError saying what to change."""
    if arquivo.size > TAMANHO_MAXIMO:
        raise ValidationError(_("O ícone pode ter até 2 MB."))
    imagem = abrir(arquivo.read())
    if imagem is None:
        raise ValidationError(_("Envie o ícone em PNG, JPEG ou WebP."))
    menor, maior = sorted(imagem.size)
    if menor < LADO_MINIMO or maior > menor * 1.05:
        raise ValidationError(
            _("O ícone precisa ser quadrado, com pelo menos %(lado)s pixels de cada lado. Este tem %(largura)s por %(altura)s.")
            % {"lado": LADO_MINIMO, "largura": imagem.width, "altura": imagem.height}
        )
    return _png(imagem.resize((LADO_GUARDADO, LADO_GUARDADO), Image.Resampling.LANCZOS))


def desenhar(*, lado, mascara=False, icone=None, logo=None, nome="", cor="#0a6aa6"):
    """The PNG of an icon. `icone` is what `preparar` gave, `logo` the organization's logo file."""
    if icone and (imagem := abrir(bytes(icone))) is not None:
        return _png(_em_quadrado(imagem, lado, MIOLO if mascara else 1))
    if logo and (imagem := abrir(bytes(logo))) is not None:
        menor, maior = sorted(imagem.size)
        if menor >= 64 and maior <= menor * QUASE_QUADRADO:
            return _png(_em_quadrado(imagem, lado, 0.56 if mascara else 0.8))
    return _png(_com_iniciais(nome, cor, lado, mascara))


def _em_quadrado(imagem, lado, parte):
    """The picture centered in a square, taking up `parte` of it, on its own background color when it has one."""
    canto = imagem.getpixel((0, 0))
    fundo = Image.new("RGB", (lado, lado), canto[:3] if canto[3] == 255 else BRANCO)
    cabe = round(lado * parte)
    menor = ImageOps.contain(imagem, (cabe, cabe), Image.Resampling.LANCZOS)
    fundo.paste(menor, ((lado - menor.width) // 2, (lado - menor.height) // 2), menor)
    return fundo


def iniciais(nome):
    """Up to two letters or digits of the name: of its first two words with a capital, or of its first words."""
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    palavras = ["".join(letra for letra in palavra if letra.isalnum()) for palavra in sem_acento.split("(")[0].split()]
    palavras = [palavra for palavra in palavras if palavra]
    escolhidas = [palavra for palavra in palavras if palavra[0].isupper() or palavra[0].isdigit()] or palavras
    return "".join(palavra[0] for palavra in escolhidas[:2]).upper()


def _com_iniciais(nome, cor, lado, mascara):
    imagem = Image.new("RGB", (lado, lado), cor)
    desenho = ImageDraw.Draw(imagem)
    letras = iniciais(nome)
    if letras:
        tamanho = 0.46 if len(letras) == 2 else 0.58
        fonte = ImageFont.load_default(size=lado * tamanho * (0.82 if mascara else 1))
        desenho.text((lado / 2, lado / 2), letras, font=fonte, fill=BRANCO, anchor="mm", stroke_width=lado // 128)
    else:  # a name with no letter this font has: three columns of a board
        for posicao, altura in ((0.28, 0.4), (0.44, 0.28), (0.6, 0.34)):
            caixa = [lado * posicao, lado * 0.3, lado * (posicao + 0.12), lado * (0.3 + altura)]
            desenho.rounded_rectangle(caixa, radius=lado * 0.02, fill=BRANCO)
    return imagem


def _png(imagem):
    saida = io.BytesIO()
    imagem.save(saida, "PNG", optimize=True)
    return saida.getvalue()
