"""Naming people, or a whole team, in a comment with an @: finding who was named, to tell them."""

import re
import unicodedata

from organizacoes.models import Membro


def _simples(texto):
    """The text without capitals or accents, letter by letter, so that positions stay the same."""
    return "".join((unicodedata.normalize("NFKD", letra)[:1] or letra).lower()[:1] or letra for letra in texto)


def achar(organizacao, texto):
    """The organization's people the text names, as {what was written: [users]}: `@Bia Lima` or, when only one person
    has that first name, `@Bia`; or everyone on a team, `@Design`, unless the name is also a person's. Capitals and
    accents make no difference."""
    if "@" not in texto:
        return {}
    completos, primeiros, equipes = {}, {}, {}
    for membro in Membro.objects.filter(organizacao=organizacao, usuario__is_active=True).select_related("usuario"):
        nome = " ".join(_simples(membro.usuario.nome_de_exibicao).split())
        if not nome:
            continue
        completos.setdefault(nome, []).append(membro.usuario)
        primeiros.setdefault(nome.split()[0], []).append(membro.usuario)
    if organizacao.recursos["equipes"]:
        for equipe in organizacao.equipes.prefetch_related("pessoas"):
            equipes[" ".join(_simples(equipe.nome).split())] = [pessoa for pessoa in equipe.pessoas.all() if pessoa.is_active]
    nomes = equipes | {nome: pessoas for nome, pessoas in primeiros.items() if len(pessoas) == 1} | completos
    if not nomes:
        return {}
    opcoes = "|".join(re.escape(nome) for nome in sorted(nomes, key=len, reverse=True))
    achados = re.finditer(rf"(?<![^\W_])(?<![@./])@({opcoes})(?!_?[^\W_])", _simples(texto))
    return {texto[achado.start() : achado.end()]: nomes[achado[1]] for achado in achados}
