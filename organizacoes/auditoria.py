"""The organization's audit log (see docs/ARCHITECTURE.md, "Organizations and access"): the services write to it, and
admins read it in the organization's Audit log page."""

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from modulos.registro import obter

from . import permissoes
from .models import RegistroDeAuditoria

Acao = RegistroDeAuditoria.Acao

FRASES = {
    Acao.ORGANIZACAO_CRIADA: gettext_lazy("criou a organização"),
    Acao.MEMBRO_ADICIONADO: gettext_lazy("adicionou %(pessoa)s com o perfil %(perfil)s"),
    Acao.MEMBRO_REMOVIDO: gettext_lazy("tirou %(pessoa)s da organização"),
    Acao.ACESSO_ALTERADO: gettext_lazy("mudou o perfil de %(pessoa)s de %(antes)s para %(depois)s"),
    Acao.PERFIL_CRIADO: gettext_lazy("criou o perfil %(perfil)s"),
    Acao.PERFIL_ALTERADO: gettext_lazy("alterou o perfil %(perfil)s"),
    Acao.PERFIL_APAGADO: gettext_lazy("apagou o perfil %(perfil)s"),
    Acao.MARCA_ALTERADA: gettext_lazy("alterou a marca da organização"),
    Acao.MODULOS_ALTERADOS: gettext_lazy("ligou ou desligou módulos"),
    Acao.RECURSOS_ALTERADOS: gettext_lazy("ligou ou desligou recursos do núcleo"),
    Acao.VOCABULARIO_ALTERADO: gettext_lazy("mudou o vocabulário"),
    Acao.FLUXO_CRIADO: gettext_lazy("criou o fluxo %(fluxo)s"),
    Acao.FLUXO_CONFIGURADO: gettext_lazy("configurou o fluxo %(fluxo)s"),
    Acao.CARD_APAGADO: gettext_lazy("apagou o card #%(numero)s %(titulo)s"),
    Acao.TAG_APAGADA: gettext_lazy("apagou a tag %(tag)s"),
    Acao.CONVITE_ENVIADO: gettext_lazy("convidou %(email)s com o perfil %(perfil)s"),
    Acao.CONVITE_CANCELADO: gettext_lazy("cancelou o convite de %(email)s"),
    Acao.CONTA_APAGADA: gettext_lazy("apagou a própria conta e saiu da organização"),
    Acao.EQUIPE_CRIADA: gettext_lazy("criou a equipe %(equipe)s"),
    Acao.EQUIPE_RENOMEADA: gettext_lazy("mudou o nome da equipe %(equipe)s"),
    Acao.EQUIPE_APAGADA: gettext_lazy("apagou a equipe %(equipe)s"),
    Acao.ENTROU_NA_EQUIPE: gettext_lazy("pôs %(pessoa)s na equipe %(equipe)s"),
    Acao.SAIU_DA_EQUIPE: gettext_lazy("tirou %(pessoa)s da equipe %(equipe)s"),
}


# the flow settings the log names when a flow is configured (trabalho.servicos.configurar_fluxo)
CAMPOS_DO_FLUXO = {
    "nome": gettext_lazy("nome"),
    "descricao": gettext_lazy("descrição"),
    "categoria": gettext_lazy("categoria"),
    "cor": gettext_lazy("cor"),
    "privado": gettext_lazy("privacidade"),
    "membros": gettext_lazy("membros do fluxo"),
    "equipes": gettext_lazy("equipes do fluxo"),
    "arquivado": gettext_lazy("arquivamento"),
    "colunas": gettext_lazy("colunas"),
    "modulos": gettext_lazy("módulos do fluxo"),
}


# actions modules log, with their label and phrase: code -> (label, phrase); see registrar_acoes
ACOES_DE_MODULOS = {}


def registrar_acoes(acoes):
    """For a module's AppConfig.ready(): the actions the module logs, as {code: (label, phrase)}. Codes start with
    the module's code, and phrases take `%(name)s` placeholders filled from the line's data."""
    ACOES_DE_MODULOS.update(acoes)


def acoes():
    """Every action of the log, for the filter: the core's and the installed modules'."""
    return [*Acao.choices, *((codigo, rotulo) for codigo, (rotulo, _frase) in ACOES_DE_MODULOS.items())]


def rotulo(codigo):
    if codigo in ACOES_DE_MODULOS:
        return str(ACOES_DE_MODULOS[codigo][0])
    return str(dict(Acao.choices).get(codigo, codigo))


class _Valores(dict):
    # a phrase may name data an older line lacks
    def __missing__(self, chave):
        return ""


def registrar(organizacao, acao, autor=None, *, pessoa=None, **dados):
    """Writes a line of the log. `autor` None means the system did it (a command, later an automation)."""
    if autor is not None and not autor.is_authenticated:
        autor = None
    if autor is None:
        dados["sistema"] = True
    return RegistroDeAuditoria.objects.create(organizacao=organizacao, acao=acao, autor=autor, pessoa=pessoa, dados=dados)


def _nome(usuario):
    return usuario.nome_de_exibicao if usuario is not None else _("pessoa removida")


def quem(registro):
    if registro.autor is not None:
        return registro.autor.nome_de_exibicao
    return _("Sistema") if registro.dados.get("sistema") else _("Pessoa removida")


def frase(registro):
    valores = _Valores((chave, valor) for chave, valor in registro.dados.items() if isinstance(valor, str))
    valores["pessoa"] = _nome(registro.pessoa)
    if registro.acao in ACOES_DE_MODULOS:
        return str(ACOES_DE_MODULOS[registro.acao][1]) % valores
    return str(FRASES.get(registro.acao, rotulo(registro.acao))) % valores


def _permissoes(codigos):
    titulos = {permissao.codigo: permissao.titulo for _titulo, lista in permissoes.grupos() for permissao in lista}
    return ", ".join(str(titulos.get(codigo, codigo)) for codigo in codigos)


def _modulos(codigos):
    return ", ".join(str(modulo.titulo) if (modulo := obter(codigo)) else codigo for codigo in codigos)


def _recursos(codigos):
    from .recursos import POR_CODIGO

    return ", ".join(str(POR_CODIGO[codigo].titulo) if codigo in POR_CODIGO else codigo for codigo in codigos)


def detalhes(registro):
    """Lines that say what exactly changed."""
    dados, linhas = registro.dados, []
    if dados.get("nome_antes"):
        linhas.append(_("Nome anterior: %(nome)s") % {"nome": dados["nome_antes"]})
    if dados.get("permissoes"):
        linhas.append(_("Pode: %(lista)s") % {"lista": _permissoes(dados["permissoes"])})
    if dados.get("incluidas"):
        linhas.append(_("Passou a poder: %(lista)s") % {"lista": _permissoes(dados["incluidas"])})
    if dados.get("retiradas"):
        linhas.append(_("Deixou de poder: %(lista)s") % {"lista": _permissoes(dados["retiradas"])})
    if dados.get("campos"):
        lista = ", ".join(str(CAMPOS_DO_FLUXO.get(campo, campo)) for campo in dados["campos"])
        linhas.append(_("Mudou: %(lista)s") % {"lista": lista})
    if dados.get("ligados"):
        linhas.append(_("Ligou: %(lista)s") % {"lista": _modulos(dados["ligados"])})
    if dados.get("desligados"):
        linhas.append(_("Desligou: %(lista)s") % {"lista": _modulos(dados["desligados"])})
    if dados.get("recursos_ligados"):
        linhas.append(_("Ligou: %(lista)s") % {"lista": _recursos(dados["recursos_ligados"])})
    if dados.get("recursos_desligados"):
        linhas.append(_("Desligou: %(lista)s") % {"lista": _recursos(dados["recursos_desligados"])})
    for idioma, termos in dados.get("vocabulario", {}).items():
        for chave, (antes, depois) in termos.items():
            linhas.append(f"{chave} ({idioma}): {antes or '—'} → {depois or '—'}")
    for campo, rotulo in (("nome", _("Nome")), ("cor", _("Cor"))):
        if campo in dados.get("marca", {}):
            antes, depois = dados["marca"][campo]
            linhas.append(f"{rotulo}: {antes or '—'} → {depois or '—'}")
    if "logo" in dados.get("marca", {}):
        linhas.append(_("Logo novo") if dados["marca"]["logo"] == "novo" else _("Logo removido"))
    return linhas
