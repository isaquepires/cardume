"""The models a module inherits from to have custom fields: a field, a choice of a list field and a value.

The module adds what they belong to. Its choices point to its fields as `campo`, with the related name `opcoes`; its
values do too, with `valores`, and have a many-to-many `opcoes` to its choices."""

from urllib.parse import urlsplit

from django.conf import settings
from django.db import models
from django.utils.formats import date_format, number_format
from django.utils.translation import gettext_lazy as _


class Tipo(models.TextChoices):
    TEXTO = "texto", _("Texto curto")
    PARAGRAFO = "paragrafo", _("Texto longo")
    NUMERO = "numero", _("Número")
    DATA = "data", _("Data")
    LISTA = "lista", _("Uma opção de uma lista")
    VARIAS = "varias", _("Várias opções de uma lista")
    SIM_NAO = "sim_nao", _("Sim ou não")
    LINK = "link", _("Link")
    PESSOA = "pessoa", _("Pessoa da organização")


def numero_curto(numero):
    """A number as people read it, with no cents when it has none."""
    return number_format(numero, decimal_pos=0 if numero == numero.to_integral_value() else 2, force_grouping=True)


class CampoBase(models.Model):
    """What the field is called and what kind of value it takes."""

    Tipo = Tipo
    COM_OPCOES = (Tipo.LISTA, Tipo.VARIAS)
    # how long a value may be, by type
    MAXIMO_DE_LETRAS = {Tipo.TEXTO: 500, Tipo.PARAGRAFO: 5000, Tipo.LINK: 500}

    nome = models.CharField(_("nome"), max_length=60)
    tipo = models.CharField(_("tipo"), max_length=10, choices=Tipo.choices, default=Tipo.TEXTO)
    ordem = models.PositiveSmallIntegerField(_("posição"), default=1, help_text=_("Os campos aparecem em ordem crescente."))
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ["ordem", "pk"]

    def __str__(self):
        return self.nome

    @property
    def tem_opcoes(self):
        return self.tipo in self.COM_OPCOES


class OpcaoBase(models.Model):
    """One choice of a list field."""

    nome = models.CharField(_("opção"), max_length=60)

    class Meta:
        abstract = True
        ordering = ["pk"]

    def __str__(self):
        return self.nome


class ValorBase(models.Model):
    """A value for a field. Only the column of the field's type is used; an empty value has no row."""

    texto = models.TextField(blank=True)
    numero = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    data = models.DateField(null=True, blank=True)
    sim = models.BooleanField(null=True, blank=True)
    pessoa = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    alterado_em = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

    def __str__(self):
        return f"{self.campo}: {self.mostrar()}"

    def mostrar(self, *, curto=False):
        """The value as people read it. `curto` shortens long texts and links, for the card faces."""
        tipo = self.campo.tipo
        if tipo in (Tipo.TEXTO, Tipo.PARAGRAFO):
            if curto and len(self.texto) > 60:
                return self.texto[:59].rstrip() + "…"
            return self.texto
        if tipo == Tipo.LINK:
            if curto:
                return urlsplit(self.texto).netloc or self.texto
            return self.texto
        if tipo == Tipo.NUMERO:
            return numero_curto(self.numero)
        if tipo == Tipo.DATA:
            return date_format(self.data, "SHORT_DATE_FORMAT")
        if tipo == Tipo.SIM_NAO:
            return str(_("Sim") if self.sim else _("Não"))
        if tipo == Tipo.PESSOA:
            return self.pessoa.nome_de_exibicao if self.pessoa else ""
        return ", ".join(opcao.nome for opcao in self.opcoes.all())

    @property
    def mostrar_curto(self):
        return self.mostrar(curto=True)

    def valor(self):
        """The value as the card's form takes it."""
        tipo = self.campo.tipo
        if tipo in (Tipo.TEXTO, Tipo.PARAGRAFO, Tipo.LINK):
            return self.texto
        if tipo == Tipo.NUMERO:
            return self.numero
        if tipo == Tipo.DATA:
            return self.data
        if tipo == Tipo.SIM_NAO:
            return self.sim
        if tipo == Tipo.PESSOA:
            return self.pessoa
        if tipo == Tipo.LISTA:
            return next(iter(self.opcoes.all()), None)
        return list(self.opcoes.all())
