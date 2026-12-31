"""The answers to a form as the contact who gave them, linked to the card."""

import re

from django.db.models import F, Func, Value
from django.utils.translation import gettext as _

from modulos.campos import respostas as comum
from modulos.importacao import normalizar
from modulos.respostas import DestinoDaResposta, ReceptorDeRespostas

from . import campos as campos_proprios
from . import servicos
from .importacao import MAXIMO, empresas_por_nome
from .models import Contato

# shorter than this, a phone is not enough to tell who someone is
DIGITOS_DE_TELEFONE = 8


class CriarContato(ReceptorDeRespostas):
    def destinos(self, organizacao, fluxo):
        return [
            DestinoDaResposta("contatos.nome", _("Nome do contato"), ("texto",)),
            DestinoDaResposta("contatos.empresa", _("Empresa do contato"), ("texto",)),
            DestinoDaResposta("contatos.email", _("Email do contato"), ("email",)),
            DestinoDaResposta("contatos.telefone", _("Telefone do contato"), ("telefone",)),
            *comum.destinos(campos_proprios.campos(organizacao), "contatos.campo"),
        ]

    def pode(self, membro):
        return membro.pode("contatos.gerenciar")

    def guardar(self, fluxo, card, respostas, autor):
        """Links the card to the contact with the answered email (or phone, without one), as it is, or to a new one."""
        organizacao = card.organizacao
        nome, empresa, email, telefone = (
            respostas.get(f"contatos.{campo}", "").strip() for campo in ("nome", "empresa", "email", "telefone")
        )
        if not (nome or email or telefone):
            return
        contato = _conhecido(organizacao, email, telefone)
        if contato is None:
            dados = {"nome": (nome or email or telefone)[: MAXIMO["nome"]], "email": email, "telefone": telefone}
            if empresa:
                dados |= _da_empresa(organizacao, empresa[: MAXIMO["nome"]], de_fora=autor is None)
            valores = comum.valores(campos_proprios.campos(organizacao), "contatos.campo", respostas)
            contato = servicos.criar_contato(organizacao, dados, valores=valores)
        contato.cards.add(card)


def _conhecido(organizacao, email, telefone):
    contatos = Contato.objects.filter(organizacao=organizacao).order_by("-tipo", "pk")  # people before companies
    if email:
        return contatos.filter(email__iexact=email).first()
    digitos = re.sub(r"\D", "", telefone)
    if len(digitos) < DIGITOS_DE_TELEFONE:
        return None
    so_digitos = Func(F("telefone"), Value(r"\D"), Value(""), Value("g"), function="regexp_replace")
    return contatos.alias(digitos=so_digitos).filter(digitos=digitos).first()


def _da_empresa(organizacao, nome, *, de_fora):
    """The new contact's company. A visitor who says they are from a company the organization already knows is not put
    in it, since its people see in the client portal what is published for it: the team reads it in the notes."""
    empresa = empresas_por_nome(organizacao).get(normalizar(nome))
    if empresa is None:
        return {"empresa": servicos.criar_contato(organizacao, {"nome": nome, "tipo": Contato.Tipo.EMPRESA})}
    if de_fora:
        return {"observacoes": _("Num formulário, disse ser da empresa %(empresa)s. Confira antes de ligar os dois.") % {"empresa": empresa.nome}}
    return {"empresa": empresa}


receptor = CriarContato()
