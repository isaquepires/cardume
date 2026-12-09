"""Atalhos para montar organizações, pessoas e fluxos nos testes."""

from django.contrib.auth import get_user_model

from organizacoes.models import Membro
from organizacoes.servicos import criar_organizacao
from trabalho import servicos


def pessoa(email, nome=""):
    # sem senha: os testes entram com force_login, e assim não perdem tempo com o hash da senha
    return get_user_model().objects.create_user(email=email, nome=nome)


def organizacao_com_admin(nome="Agência Maré", email="ana@example.com"):
    admin = pessoa(email, "Ana Souza")
    return criar_organizacao(nome, admin), admin


def membro(organizacao, email, papel=Membro.Papel.MEMBRO, nome=""):
    usuario = pessoa(email, nome)
    Membro.objects.create(organizacao=organizacao, usuario=usuario, papel=papel)
    return usuario


def membro_de(organizacao, usuario):
    return Membro.objects.get(organizacao=organizacao, usuario=usuario)


def fluxo(organizacao, autor, nome="Comercial", colunas=("Entrada", "Proposta", "Fechado"), privado=False):
    return servicos.criar_fluxo(organizacao, nome, autor, colunas=list(colunas), privado=privado)
