from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Arquivo(models.Model):
    """A file of the organization: of a card, or of the organization as a whole (no card). Its content lives in the
    database, in a table of its own (`Conteudo`), so a copy of the database is still a copy of Cardume."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    card = models.ForeignKey("trabalho.Card", null=True, blank=True, on_delete=models.CASCADE, related_name="arquivos")
    nome = models.CharField(_("nome"), max_length=200)
    tipo = models.CharField(max_length=100, blank=True)
    tamanho = models.PositiveBigIntegerField()
    enviado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    enviado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-enviado_em", "-pk"]
        verbose_name = _("arquivo")
        indexes = [models.Index(fields=["organizacao", "card"])]

    def __str__(self):
        return self.nome


class Conteudo(models.Model):
    """The bytes of a file, apart from its description so that listing files never loads them."""

    arquivo = models.OneToOneField(Arquivo, on_delete=models.CASCADE, primary_key=True, related_name="conteudo")
    dados = models.BinaryField()


class Capa(models.Model):
    """The picture on a card's face on the board, chosen among the card's files. It is a small copy of the file, so a
    board never loads whole photos; it goes away with the file."""

    card = models.OneToOneField("trabalho.Card", on_delete=models.CASCADE, primary_key=True, related_name="+")
    arquivo = models.OneToOneField(Arquivo, on_delete=models.CASCADE, related_name="capa")
    imagem = models.BinaryField()
