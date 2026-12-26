from urllib.parse import urlsplit

from django.conf import settings
from django.db import models
from django.utils.formats import date_format, number_format
from django.utils.translation import gettext_lazy as _

from trabalho.models import Fluxo


class CampoQuerySet(models.QuerySet):
    def visiveis_para(self, membro):
        """The fields of the flows the member sees."""
        return self.filter(organizacao_id=membro.organizacao_id, fluxo__in=Fluxo.objects.visiveis_para(membro))


class Campo(models.Model):
    """A custom field of a flow's cards: what it is called, what kind of value it takes and whether the card faces on
    the board show it. A card shows the fields of every flow it is in."""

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

    COM_OPCOES = (Tipo.LISTA, Tipo.VARIAS)
    # how long a value may be, by type
    MAXIMO_DE_LETRAS = {Tipo.TEXTO: 500, Tipo.PARAGRAFO: 5000, Tipo.LINK: 500}

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    fluxo = models.ForeignKey(Fluxo, on_delete=models.CASCADE, related_name="campos")
    nome = models.CharField(_("nome"), max_length=60)
    tipo = models.CharField(_("tipo"), max_length=10, choices=Tipo.choices, default=Tipo.TEXTO)
    no_quadro = models.BooleanField(
        _("mostrar no quadro"), default=False, help_text=_("O valor aparece na capa do card, abaixo das tags.")
    )
    ordem = models.PositiveSmallIntegerField(_("posição"), default=1, help_text=_("Os campos aparecem em ordem crescente."))
    criado_em = models.DateTimeField(auto_now_add=True)

    objects = CampoQuerySet.as_manager()

    class Meta:
        ordering = ["ordem", "pk"]
        constraints = [models.UniqueConstraint(fields=["fluxo", "nome"], name="um_nome_por_fluxo")]

    def __str__(self):
        return self.nome

    @property
    def tem_opcoes(self):
        return self.tipo in self.COM_OPCOES


class Opcao(models.Model):
    """One choice of a list field."""

    campo = models.ForeignKey(Campo, on_delete=models.CASCADE, related_name="opcoes")
    nome = models.CharField(_("opção"), max_length=60)

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return self.nome


class Valor(models.Model):
    """A card's value for a field. Only the column of the field's type is used; an empty value has no row."""

    card = models.ForeignKey("trabalho.Card", on_delete=models.CASCADE, related_name="+")
    campo = models.ForeignKey(Campo, on_delete=models.CASCADE, related_name="valores")
    texto = models.TextField(blank=True)
    numero = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    data = models.DateField(null=True, blank=True)
    sim = models.BooleanField(null=True, blank=True)
    pessoa = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    opcoes = models.ManyToManyField(Opcao, blank=True, related_name="+")
    alterado_em = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["card", "campo"], name="um_valor_por_campo")]

    def __str__(self):
        return f"{self.campo}: {self.mostrar()}"

    def mostrar(self, *, curto=False):
        """The value as people read it. `curto` shortens long texts and links, for the card faces."""
        tipo = self.campo.tipo
        if tipo in (Campo.Tipo.TEXTO, Campo.Tipo.PARAGRAFO):
            if curto and len(self.texto) > 60:
                return self.texto[:59].rstrip() + "…"
            return self.texto
        if tipo == Campo.Tipo.LINK:
            if curto:
                return urlsplit(self.texto).netloc or self.texto
            return self.texto
        if tipo == Campo.Tipo.NUMERO:
            casas = 0 if self.numero == self.numero.to_integral_value() else 2
            return number_format(self.numero, decimal_pos=casas, force_grouping=True)
        if tipo == Campo.Tipo.DATA:
            return date_format(self.data, "SHORT_DATE_FORMAT")
        if tipo == Campo.Tipo.SIM_NAO:
            return str(_("Sim") if self.sim else _("Não"))
        if tipo == Campo.Tipo.PESSOA:
            return self.pessoa.nome_de_exibicao if self.pessoa else ""
        return ", ".join(opcao.nome for opcao in self.opcoes.all())

    def valor(self):
        """The value as the card's form takes it."""
        tipo = self.campo.tipo
        if tipo in (Campo.Tipo.TEXTO, Campo.Tipo.PARAGRAFO, Campo.Tipo.LINK):
            return self.texto
        if tipo == Campo.Tipo.NUMERO:
            return self.numero
        if tipo == Campo.Tipo.DATA:
            return self.data
        if tipo == Campo.Tipo.SIM_NAO:
            return self.sim
        if tipo == Campo.Tipo.PESSOA:
            return self.pessoa
        if tipo == Campo.Tipo.LISTA:
            return next(iter(self.opcoes.all()), None)
        return list(self.opcoes.all())
