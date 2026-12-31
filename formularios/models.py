import secrets

from django.db import models
from django.utils.translation import gettext_lazy as _

from modulos.respostas import ARQUIVO


def _chave():
    return secrets.token_urlsafe(12)


def separar_opcoes(texto):
    return [linha.strip() for linha in texto.splitlines() if linha.strip()]


class Formulario(models.Model):
    """A page whose answers become cards in a column of a flow: public (anyone with the link) or only for the
    organization's members. Its address carries a random key, so it cannot be guessed."""

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    nome = models.CharField(_("nome"), max_length=120)
    descricao = models.TextField(_("texto de abertura"), blank=True, help_text=_("Aparece no alto do formulário."))
    coluna = models.ForeignKey(
        "trabalho.Coluna",
        verbose_name=_("coluna"),
        on_delete=models.CASCADE,
        related_name="+",
        help_text=_("Cada resposta vira um card nesta coluna."),
    )
    publico = models.BooleanField(
        _("público"), default=True, help_text=_("Qualquer pessoa com o link responde. Desmarcado, só quem é da organização.")
    )
    ativo = models.BooleanField(_("recebendo respostas"), default=True)
    agradecimento = models.CharField(
        _("mensagem depois de enviar"), max_length=300, blank=True, help_text=_("Vazio: “Recebemos a sua resposta. Obrigado!”")
    )
    chave = models.CharField(max_length=24, unique=True, default=_chave, editable=False)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["nome", "pk"]
        verbose_name = _("formulário")

    def __str__(self):
        return self.nome


class Pergunta(models.Model):
    class Tipo(models.TextChoices):
        TEXTO = "texto", _("Texto curto")
        PARAGRAFO = "paragrafo", _("Texto longo")
        EMAIL = "email", _("Email")
        TELEFONE = "telefone", _("Telefone")
        NUMERO = "numero", _("Número")
        DATA = "data", _("Data")
        LISTA = "lista", _("Uma opção de uma lista")
        SIM_NAO = "sim_nao", _("Sim ou não")
        ARQUIVO = ARQUIVO, _("Arquivos")

    formulario = models.ForeignKey(Formulario, on_delete=models.CASCADE, related_name="perguntas")
    rotulo = models.CharField(_("pergunta"), max_length=200)
    tipo = models.CharField(_("tipo"), max_length=10, choices=Tipo.choices, default=Tipo.TEXTO)
    obrigatoria = models.BooleanField(_("obrigatória"), default=False)
    opcoes = models.TextField(_("opções"), blank=True, help_text=_("Para listas: uma opção por linha."))
    titulo = models.BooleanField(
        _("vira o título do card"), default=False, help_text=_("A resposta a esta pergunta dá nome ao card.")
    )
    # the code of a place a module offers (`modulos.respostas.DestinoDaResposta`)
    destino = models.CharField(_("a resposta também vai para"), max_length=80, blank=True)
    ordem = models.PositiveSmallIntegerField(_("ordem"), default=0)

    class Meta:
        ordering = ["ordem", "pk"]

    def __str__(self):
        return self.rotulo

    def lista_de_opcoes(self):
        return separar_opcoes(self.opcoes)


class Resposta(models.Model):
    """One answer, kept with the card it became: the questions and answers as they were when it was sent."""

    formulario = models.ForeignKey(Formulario, on_delete=models.CASCADE, related_name="respostas")
    card = models.ForeignKey("trabalho.Card", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    # [[question, answer], ...]
    dados = models.JSONField(default=list)
    recebida_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-recebida_em", "-pk"]
