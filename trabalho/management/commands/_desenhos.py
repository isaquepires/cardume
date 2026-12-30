"""The pictures of the example's cards, drawn here so that the repository carries no photos."""

import io
import math

from PIL import Image, ImageDraw

LARGURA, ALTURA = 1120, 560
# drawn larger and then reduced, for smooth edges
ESCALA = 2


class _Tela:
    def __init__(self, fundo):
        self.imagem = Image.new("RGB", (LARGURA * ESCALA, ALTURA * ESCALA), fundo)
        self.traco = ImageDraw.Draw(self.imagem)

    def _pontos(self, medidas):
        return [medida * ESCALA for medida in medidas]

    def elipse(self, *medidas, cor):
        self.traco.ellipse(self._pontos(medidas), fill=cor)

    def caixa(self, *medidas, cor, raio=0):
        self.traco.rounded_rectangle(self._pontos(medidas), raio * ESCALA, fill=cor)

    def linha(self, *medidas, cor, largura):
        self.traco.line(self._pontos(medidas), fill=cor, width=largura * ESCALA)

    def arco(self, *medidas, de, ate, cor, largura):
        self.traco.arc(self._pontos(medidas), de, ate, fill=cor, width=largura * ESCALA)

    def png(self):
        saida = io.BytesIO()
        self.imagem.resize((LARGURA, ALTURA), Image.Resampling.LANCZOS).save(saida, "PNG")
        return saida.getvalue()


def padaria():
    """A bakery's window: an awning over loaves on a shelf."""
    tela = _Tela("#f6dfb8")
    for n in range(8):
        tela.caixa(n * 140, 0, n * 140 + 140, 120, cor="#c8502e" if n % 2 == 0 else "#fff6e6")
        tela.elipse(n * 140, 70, n * 140 + 140, 170, cor="#c8502e" if n % 2 == 0 else "#fff6e6")
    tela.caixa(0, 455, LARGURA, 485, cor="#8a5a34")
    for x, largura in ((110, 260), (430, 260), (750, 260)):
        tela.caixa(x, 320, x + largura, 456, cor="#b9702f", raio=66)
        tela.caixa(x + 10, 326, x + largura - 10, 420, cor="#d68f45", raio=46)
        for corte in range(3):
            inicio = x + 62 + corte * 56
            tela.linha(inicio, 395, inicio + 28, 345, cor="#f6dfb8", largura=11)
    return tela.png()


def cafe():
    """A cup of coffee seen from the side, with steam."""
    tela = _Tela("#24483f")
    tela.elipse(700, -160, 1240, 380, cor="#2f5b50")
    tela.elipse(330, 440, 790, 510, cor="#1b382f")
    tela.arco(650, 250, 800, 400, de=-90, ate=90, cor="#f3e9da", largura=26)
    tela.caixa(400, 220, 720, 470, cor="#f3e9da", raio=90)
    tela.caixa(400, 220, 720, 320, cor="#f3e9da")
    tela.elipse(400, 192, 720, 250, cor="#fffaf1")
    tela.elipse(422, 203, 698, 241, cor="#5b3421")
    for x in (490, 560, 630):
        tela.arco(x - 22, 90, x + 22, 134, de=90, ate=270, cor="#8fb3a7", largura=9)
        tela.arco(x - 22, 125, x + 22, 169, de=-90, ate=90, cor="#8fb3a7", largura=9)
    return tela.png()


def flores():
    """Flowers in a row, each of a color."""
    tela = _Tela("#e6eef8")
    tela.caixa(0, 470, LARGURA, ALTURA, cor="#7ea36a")
    for n, (cor, altura) in enumerate((("#d9487d", 230), ("#f0a92b", 180), ("#7a4fc4", 250), ("#e2603a", 195), ("#d9487d", 240))):
        x = 160 + n * 200
        tela.linha(x, altura, x, 500, cor="#4e7a45", largura=12)
        tela.elipse(x, 370, x + 74, 408, cor="#4e7a45")
        for petala in range(6):
            angulo = math.tau * petala / 6
            centro_x, centro_y = x + 46 * math.cos(angulo), altura + 46 * math.sin(angulo)
            tela.elipse(centro_x - 38, centro_y - 38, centro_x + 38, centro_y + 38, cor=cor)
        tela.elipse(x - 28, altura - 28, x + 28, altura + 28, cor="#fff3cf")
    return tela.png()
