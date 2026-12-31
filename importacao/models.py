from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from organizacoes.models import Organizacao
from trabalho.models import Card, Fluxo


class Importacao(models.Model):
    """A file of cards, or of something of another module, that someone brought. As a draft it keeps the file's table
    and the person's choices, while they check what will be created; once done, only what it created, so that it can be
    undone."""

    class Situacao(models.TextChoices):
        RASCUNHO = "rascunho", _("Em conferência")
        FEITA = "feita", _("Importada")
        DESFEITA = "desfeita", _("Desfeita")

    class Origem(models.TextChoices):
        PLANILHA = "planilha", _("Planilha")
        TRELLO = "trello", _("Trello")

    organizacao = models.ForeignKey(Organizacao, on_delete=models.CASCADE, related_name="importacoes")
    criada_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    criada_em = models.DateTimeField(auto_now_add=True)
    arquivo = models.CharField(_("arquivo"), max_length=200)
    origem = models.CharField(max_length=10, choices=Origem.choices)
    # the code of the module whose importer takes the file; empty for cards
    o_que = models.CharField(max_length=40, blank=True)
    situacao = models.CharField(max_length=10, choices=Situacao.choices, default=Situacao.RASCUNHO)
    # where the cards go; None while the import is to create the flow, called `nome_do_fluxo`
    fluxo = models.ForeignKey(Fluxo, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    nome_do_fluxo = models.CharField(max_length=120, blank=True)
    privado = models.BooleanField(default=False)
    # leitura.Tabela and the choices of plano.py, only while it is a draft
    tabela = models.JSONField(null=True, blank=True)
    escolhas = models.JSONField(default=dict, blank=True)

    feita_em = models.DateTimeField(null=True, blank=True)
    desfeita_em = models.DateTimeField(null=True, blank=True)
    total = models.PositiveIntegerField(default=0)
    cards = models.ManyToManyField(Card, blank=True, related_name="+")
    # what the import wrote about the cards: anything else that refers to one of them came later, from its use
    tabelas = models.JSONField(default=list, blank=True)
    # the ids of what it created, when it is not cards
    criados = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-criada_em", "-pk"]
        indexes = [models.Index(fields=["situacao", "criada_em"])]

    def __str__(self):
        return self.arquivo
