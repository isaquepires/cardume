"""The files people send with their answers to a form go into the card's files."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.template.defaultfilters import filesizeformat
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from modulos.respostas import ARQUIVO, DestinoDaResposta, ReceptorDeRespostas

from . import servicos

# how much room there is left is not a visitor's business
SEM_ESPACO = gettext_lazy("Não deu para receber os arquivos agora. Tente mais tarde ou avise quem mandou o formulário.")


class ReceberArquivos(ReceptorDeRespostas):
    def destinos(self, organizacao, fluxo):
        return [DestinoDaResposta("arquivos.card", _("Arquivos do card"), (ARQUIVO,))]

    def conferir(self, organizacao, valor):
        limite = settings.ARQUIVOS_TAMANHO_MAXIMO_MB * servicos.MB
        for envio in valor:
            if envio.size > limite:
                raise ValidationError(
                    _("%(nome)s passa do tamanho máximo de %(limite)s.") % {"nome": envio.name, "limite": filesizeformat(limite)}
                )
        if sum(envio.size for envio in valor) > servicos.cota(organizacao) - servicos.usado(organizacao):
            raise ValidationError(SEM_ESPACO)

    def guardar(self, fluxo, card, respostas, autor):
        for envios in respostas.values():
            for envio in envios:
                try:
                    servicos.enviar(card.organizacao, envio, autor, card=card)
                except ValidationError as erro:
                    # another answer took the room in the meantime
                    raise ValidationError(SEM_ESPACO) from erro


receptor = ReceberArquivos()
