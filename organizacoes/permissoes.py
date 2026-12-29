"""The permissions of the core and of the installed modules, and what the built-in profiles get (see
docs/ARCHITECTURE.md, "Organizations and access"). Administration (people, profiles, settings) is not a permission:
it belongs to admins alone, so nobody can give themselves more power than they have."""

from django.utils.translation import gettext_lazy as _

from modulos.registro import Permissao, disponiveis, instalados

NUCLEO = (
    (
        _("Fluxos"),
        (
            Permissao("fluxos.ver_publicos", _("Ver os fluxos públicos da organização")),
            Permissao("fluxos.criar", _("Criar fluxos")),
            Permissao("fluxos.configurar", _("Configurar os fluxos que vê: nome, colunas, privacidade e membros")),
        ),
    ),
    (
        _("Cards"),
        (
            Permissao("cards.criar", _("Criar cards")),
            Permissao("cards.editar", _("Editar, mover, vincular e mudar o status dos cards")),
            Permissao(
                "cards.apagar",
                _("Apagar de vez qualquer card que vê (quem criou um já pode, enquanto ninguém mais mexeu nele)"),
                membros=False,
            ),
            Permissao("cards.comentar", _("Comentar nos cards"), convidados=True),
        ),
    ),
    (
        _("Tarefas e tags"),
        (
            Permissao("tarefas.gerenciar", _("Criar tarefas nos cards e concluir as de outras pessoas")),
            Permissao("tags.gerenciar", _("Criar e apagar tags")),
        ),
    ),
    (
        _("Visibilidade"),
        (
            Permissao(
                "organizacao.ver_tudo",
                _("Ver todos os fluxos, cards e tarefas, inclusive os privados"),
                membros=False,
            ),
        ),
    ),
)


def grupos(organizacao=None):
    """(title, permissions) pairs: the core's, then those of each installed module (of the organization's plan, when an
    organization is given)."""
    modulos = disponiveis(organizacao) if organizacao is not None else instalados()
    return [*NUCLEO, *((modulo.titulo, modulo.permissoes) for modulo in modulos if modulo.permissoes)]


def codigos():
    return {permissao.codigo for _titulo, lista in grupos() for permissao in lista}


def do_papel(papel):
    """The permissions of a built-in profile ("admin", "membro" or "convidado")."""
    todas = [permissao for _titulo, lista in grupos() for permissao in lista]
    if papel == "admin":
        return {permissao.codigo for permissao in todas}
    if papel == "membro":
        return {permissao.codigo for permissao in todas if permissao.membros}
    if papel == "convidado":
        return {permissao.codigo for permissao in todas if permissao.convidados}
    return set()
