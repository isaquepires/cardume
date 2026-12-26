import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from .erros import explicar

# after someone writes, WhatsApp lets the company answer freely for this long; later, only with an approved template
JANELA = timedelta(hours=24)


def _chave():
    return secrets.token_urlsafe(24)


class Conta(models.Model):
    """The organization's number on Meta's WhatsApp Business Platform, through an app of its own there."""

    organizacao = models.OneToOneField("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="whatsapp")
    # part of the address Meta calls, and the word it says when it checks that address
    chave = models.CharField(max_length=64, unique=True, default=_chave, editable=False)
    codigo_de_verificacao = models.CharField(max_length=64, default=_chave, editable=False)
    numero_id = models.CharField(_("identificação do número de telefone"), max_length=40)
    conta_id = models.CharField(_("identificação da conta do WhatsApp Business"), max_length=40)
    # these two go to Meta or sign what comes from it, so they are kept as they are; no page shows them back
    token = models.TextField(_("token de acesso"))
    segredo = models.CharField(_("chave secreta do app"), max_length=200)
    # as Meta shows them
    numero = models.CharField(_("número"), max_length=40, blank=True)
    nome = models.CharField(_("nome"), max_length=200, blank=True)
    # where new conversations become cards; empty, it is the service inbox's
    coluna = models.ForeignKey(
        "trabalho.Coluna", verbose_name=_("coluna"), null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    lider = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("líder"), null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    pais = models.CharField(_("código do país"), max_length=4, default="55")
    # the approved templates Cardume can send, as servicos.ler_modelo leaves them, and how many it cannot
    modelos = models.JSONField(default=list, blank=True)
    modelos_fora = models.PositiveIntegerField(default=0)
    modelos_em = models.DateTimeField(null=True, blank=True)
    conectada_em = models.DateTimeField(default=timezone.now)
    # what tells the admin whether it works
    chamada_em = models.DateTimeField(null=True, blank=True)
    assinatura_recusada_em = models.DateTimeField(null=True, blank=True)
    token_recusado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("conta do WhatsApp")
        verbose_name_plural = _("contas do WhatsApp")

    def __str__(self):
        return f"{self.organizacao}: {self.numero}"


class Conversa(models.Model):
    """The conversation with one person. WhatsApp has no subjects or threads: `card` is where it is happening now."""

    conta = models.ForeignKey(Conta, on_delete=models.CASCADE, related_name="conversas")
    contato = models.ForeignKey("contatos.Contato", on_delete=models.CASCADE, related_name="conversas_do_whatsapp")
    # digits only, with the country code, as WhatsApp writes it; empty for someone with a username who hides it
    telefone = models.CharField(_("telefone"), max_length=20, blank=True)
    # the person's id for this company, which WhatsApp always sends
    usuario_id = models.CharField(max_length=160, blank=True)
    card = models.ForeignKey("trabalho.Card", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    janela_ate = models.DateTimeField(null=True, blank=True)
    ultima_em = models.DateTimeField(null=True, blank=True)
    # whether the last word was theirs
    esperando_resposta = models.BooleanField(default=False)

    class Meta:
        ordering = ["-ultima_em", "-pk"]
        verbose_name = _("conversa do WhatsApp")
        verbose_name_plural = _("conversas do WhatsApp")
        constraints = [
            models.UniqueConstraint(
                fields=["conta", "telefone"], condition=~Q(telefone=""), name="uma_conversa_por_telefone"
            ),
            models.UniqueConstraint(
                fields=["conta", "usuario_id"], condition=~Q(usuario_id=""), name="uma_conversa_por_usuario_id"
            ),
        ]

    def __str__(self):
        return str(self.contato)

    @property
    def aberta(self):
        """Whether the company may write freely now."""
        return self.janela_ate is not None and self.janela_ate > timezone.now()


class Mensagem(models.Model):
    """A message of a conversation. It stays with the card, like a comment, when the contact is deleted; only the
    links to the person go."""

    class Direcao(models.TextChoices):
        ENVIADA = "enviada", _("Enviada")
        RECEBIDA = "recebida", _("Recebida")

    class Tipo(models.TextChoices):
        TEXTO = "texto", _("Texto")
        IMAGEM = "imagem", _("Foto")
        VIDEO = "video", _("Vídeo")
        AUDIO = "audio", _("Áudio")
        DOCUMENTO = "documento", _("Documento")
        FIGURINHA = "figurinha", _("Figurinha")
        LOCALIZACAO = "localizacao", _("Localização")
        CONTATO = "contato", _("Contato")
        MODELO = "modelo", _("Modelo")
        OUTRO = "outro", _("Mensagem que só aparece no celular de quem mandou")

    class Situacao(models.TextChoices):
        ENVIANDO = "enviando", _("enviando")
        ENVIADA = "enviada", _("enviada")
        ENTREGUE = "entregue", _("entregue")
        LIDA = "lida", _("lida")
        FALHOU = "falhou", _("não chegou")

    class Midia(models.TextChoices):
        PENDENTE = "pendente", _("baixando")
        SALVA = "salva", _("salva")
        FALHOU = "falhou", _("não baixou")

    organizacao = models.ForeignKey("organizacoes.Organizacao", on_delete=models.CASCADE, related_name="+")
    # without one, the message waits for the organization to say where new conversations go
    card = models.ForeignKey(
        "trabalho.Card", null=True, blank=True, on_delete=models.CASCADE, related_name="mensagens_do_whatsapp"
    )
    conversa = models.ForeignKey(Conversa, null=True, blank=True, on_delete=models.SET_NULL, related_name="mensagens")
    contato = models.ForeignKey(
        "contatos.Contato", null=True, blank=True, on_delete=models.SET_NULL, related_name="mensagens_do_whatsapp"
    )
    direcao = models.CharField(_("direção"), max_length=8, choices=Direcao.choices)
    tipo = models.CharField(_("tipo"), max_length=12, choices=Tipo.choices, default=Tipo.TEXTO)
    texto = models.TextField(_("mensagem"), blank=True)
    enviada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # the moment WhatsApp gives for what comes in
    enviada_em = models.DateTimeField(default=timezone.now)
    # WhatsApp's own id for it
    wamid = models.CharField(max_length=250, blank=True)
    situacao = models.CharField(_("situação"), max_length=8, choices=Situacao.choices, blank=True)
    # why it did not arrive: Meta's code and words, or a sentence of ours when there is no code
    erro_codigo = models.IntegerField(null=True, blank=True)
    erro = models.CharField(_("erro"), max_length=300, blank=True)
    # the message it answers, quoted by the person
    resposta_a = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # the emoji the person left on a message of ours
    reacao = models.CharField(max_length=40, blank=True)
    # a photo, audio or document: WhatsApp keeps it for a few days, and the worker brings it into the card's files
    midia_id = models.CharField(max_length=100, blank=True)
    midia_nome = models.CharField(max_length=200, blank=True)
    midia_situacao = models.CharField(max_length=8, choices=Midia.choices, blank=True)
    midia_erro = models.CharField(max_length=300, blank=True)
    midia_tentativas = models.PositiveSmallIntegerField(default=0)
    midia_tentar_em = models.DateTimeField(null=True, blank=True)
    arquivo = models.ForeignKey("arquivos.Arquivo", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["enviada_em", "pk"]
        verbose_name = _("mensagem do WhatsApp")
        verbose_name_plural = _("mensagens do WhatsApp")
        constraints = [
            # WhatsApp may tell about the same message more than once
            models.UniqueConstraint(
                fields=["organizacao", "wamid"], condition=~Q(wamid=""), name="uma_mensagem_por_wamid"
            )
        ]
        indexes = [
            models.Index(
                fields=["midia_tentar_em"], condition=Q(midia_situacao="pendente"), name="whatsapp_midia_pendente"
            )
        ]

    def __str__(self):
        return self.resumo[:60]

    @property
    def resumo(self):
        return self.texto or self.get_tipo_display()

    @property
    def motivo(self):
        """Why it did not arrive, in the reader's language."""
        if self.erro_codigo is not None:
            return explicar(self.erro_codigo, self.erro)
        return gettext(self.erro) if self.erro else ""
