"""Shortcuts for building organizations, people and flows in tests."""

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model

from organizacoes.models import Membro
from organizacoes.servicos import criar_organizacao
from trabalho import servicos


def pessoa(email, nome="", confirmado=False):
    # no password: tests sign in with force_login, so they spend no time hashing passwords
    usuario = get_user_model().objects.create_user(email=email, nome=nome)
    if confirmado:
        EmailAddress.objects.create(user=usuario, email=usuario.email, verified=True, primary=True)
    return usuario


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


def ler_xlsx(conteudo):
    """A workbook's single sheet as rows of values: text as written, numbers as text (as the XML keeps them), dates
    as their day numbers. Each row is padded with "" up to its last cell."""
    import io
    import zipfile
    from xml.etree import ElementTree

    tipo = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(conteudo)) as arquivo:
        folha = ElementTree.fromstring(arquivo.read("xl/worksheets/sheet1.xml"))
    linhas = []
    for linha in folha.iter(f"{tipo}row"):
        valores = {}
        for celula in linha:
            coluna = "".join(letra for letra in celula.get("r") if letra.isalpha())
            indice = 0
            for letra in coluna:
                indice = indice * 26 + ord(letra) - 64
            texto = celula.find(f"{tipo}is/{tipo}t")
            valores[indice - 1] = texto.text if texto is not None else celula.find(f"{tipo}v").text
        linhas.append([valores.get(indice, "") for indice in range(max(valores, default=-1) + 1)])
    return linhas
