import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from modulos.registro import disponiveis, instalados, ligados

from . import permissoes
from .auditoria import Acao, registrar
from .marca import validar_cor, validar_logo
from .models import Logo, Membro, Organizacao, Perfil, Plano

PAPEIS_PRONTOS = (Membro.Papel.ADMIN, Membro.Papel.MEMBRO, Membro.Papel.CONVIDADO)


@transaction.atomic
def criar_organizacao(nome, usuario):
    """Creates the organization with its creator as admin."""
    nome = nome.strip()
    if not nome:
        raise ValidationError(_("A organização precisa de um nome."))
    plano = Plano.objects.filter(padrao=True).first()
    organizacao = Organizacao.objects.create(nome=nome, slug=Organizacao.slug_livre(nome), plano=plano)
    Membro.objects.create(organizacao=organizacao, usuario=usuario, papel=Membro.Papel.ADMIN)
    registrar(organizacao, Acao.ORGANIZACAO_CRIADA, usuario)
    return organizacao


def opcoes_de_acesso(organizacao):
    """The profiles a member can have, as (value, name): the built-in roles, then the organization's custom profiles
    ("perfil:<id>")."""
    prontos = [(papel.value, papel.label) for papel in PAPEIS_PRONTOS]
    return [*prontos, *((f"perfil:{perfil.pk}", perfil.nome) for perfil in organizacao.perfis.all())]


def _ler_acesso(organizacao, valor):
    """(papel, perfil) from a value of opcoes_de_acesso."""
    if valor in PAPEIS_PRONTOS:
        return valor, None
    numero = valor.removeprefix("perfil:")
    if valor.startswith("perfil:") and numero.isdigit():
        perfil = organizacao.perfis.filter(pk=int(numero)).first()
        if perfil is not None:
            return Membro.Papel.PERSONALIZADO, perfil
    raise ValidationError(_("Perfil de acesso inválido."))


def adicionar_membro(organizacao, email, acesso=Membro.Papel.MEMBRO, *, por=None):
    """Adds a person who already has a Cardume account to the organization (email invitations come in phase 3)."""
    usuario = get_user_model().objects.filter(email__iexact=email.strip()).first()
    if usuario is None:
        raise ValidationError(
            _("Ninguém com esse e-mail tem conta no %(produto)s. Peça para a pessoa se cadastrar antes.")
            % {"produto": settings.MARCA_NOME}
        )
    papel, perfil = _ler_acesso(organizacao, acesso)
    membro, criado = Membro.objects.get_or_create(
        organizacao=organizacao, usuario=usuario, defaults={"papel": papel, "perfil": perfil}
    )
    if not criado:
        raise ValidationError(_("%(pessoa)s já faz parte da organização.") % {"pessoa": usuario})
    registrar(organizacao, Acao.MEMBRO_ADICIONADO, por, pessoa=usuario, perfil=str(membro.acesso))
    return membro


def _sobra_um_admin(membro, novo_papel=None):
    if not membro.e_admin or novo_papel == Membro.Papel.ADMIN:
        return True
    outros = Membro.objects.filter(organizacao_id=membro.organizacao_id, papel=Membro.Papel.ADMIN).exclude(pk=membro.pk)
    return outros.exists()


def alterar_papel(membro, acesso, *, por=None):
    """Gives the member a built-in role or a custom profile (a value of opcoes_de_acesso)."""
    papel, perfil = _ler_acesso(membro.organizacao, acesso)
    if not _sobra_um_admin(membro, papel):
        raise ValidationError(_("A organização precisa de pelo menos um administrador."))
    antes = str(membro.acesso)
    membro.papel, membro.perfil = papel, perfil
    membro.save(update_fields=["papel", "perfil"])
    if str(membro.acesso) != antes:
        registrar(
            membro.organizacao, Acao.ACESSO_ALTERADO, por, pessoa=membro.usuario, antes=antes, depois=str(membro.acesso)
        )


def _dados_do_perfil(organizacao, nome, codigos, perfil=None):
    """Checks a custom profile's name and permissions. The permissions the form does not show (of modules taken out
    of the installation or of the plan) stay as they were."""
    nome = nome.strip()
    if not nome:
        raise ValidationError(_("O perfil precisa de um nome."))
    if nome.casefold() in {str(papel.label).casefold() for papel in PAPEIS_PRONTOS}:
        raise ValidationError(_("%(nome)s é o nome de um perfil pronto. Escolha outro.") % {"nome": nome})
    mesmos = organizacao.perfis.filter(nome__iexact=nome).exclude(pk=perfil.pk if perfil else None)
    if mesmos.exists():
        raise ValidationError(_("Já existe um perfil chamado %(nome)s.") % {"nome": nome})
    mostradas = {permissao.codigo for _titulo, lista in permissoes.grupos(organizacao) for permissao in lista}
    desconhecidas = set(codigos) - mostradas
    if desconhecidas:
        raise ValidationError(_("Permissão desconhecida: %(codigos)s.") % {"codigos": ", ".join(sorted(desconhecidas))})
    guardadas = set(perfil.permissoes) - mostradas if perfil else set()
    return nome, sorted(set(codigos) | guardadas)


def criar_perfil(organizacao, nome, codigos, *, por=None):
    nome, codigos = _dados_do_perfil(organizacao, nome, codigos)
    perfil = Perfil.objects.create(organizacao=organizacao, nome=nome, permissoes=codigos)
    registrar(organizacao, Acao.PERFIL_CRIADO, por, perfil=nome, permissoes=codigos)
    return perfil


def alterar_perfil(perfil, nome, codigos, *, por=None):
    nome_antes, antes = perfil.nome, set(perfil.permissoes)
    perfil.nome, perfil.permissoes = _dados_do_perfil(perfil.organizacao, nome, codigos, perfil)
    perfil.save(update_fields=["nome", "permissoes"])
    depois = set(perfil.permissoes)
    if nome_antes != perfil.nome or antes != depois:
        registrar(
            perfil.organizacao,
            Acao.PERFIL_ALTERADO,
            por,
            perfil=perfil.nome,
            nome_antes=nome_antes if nome_antes != perfil.nome else "",
            incluidas=sorted(depois - antes),
            retiradas=sorted(antes - depois),
        )


def apagar_perfil(perfil, *, por=None):
    """Deletes a custom profile nobody has."""
    total = perfil.membros.count()
    if total:
        raise ValidationError(
            ngettext(
                "%(total)s pessoa tem este perfil. Mude o perfil dela antes de apagar.",
                "%(total)s pessoas têm este perfil. Mude o perfil delas antes de apagar.",
                total,
            )
            % {"total": total}
        )
    perfil.delete()
    registrar(perfil.organizacao, Acao.PERFIL_APAGADO, por, perfil=perfil.nome)


def remover_membro(membro, *, por=None):
    if not _sobra_um_admin(membro):
        raise ValidationError(_("A organização precisa de pelo menos um administrador."))
    membro.delete()
    registrar(membro.organizacao, Acao.MEMBRO_REMOVIDO, por, pessoa=membro.usuario)


@transaction.atomic
def alterar_marca(organizacao, *, nome=None, cor=None, logo=None, remover_logo=False, por=None):
    """Changes the organization's name and brand. `cor` empty goes back to the installation's color; `logo` is an
    uploaded file, checked by marca.validar_logo."""
    campos, mudancas = [], {}
    if nome is not None:
        nome = nome.strip()
        if not nome:
            raise ValidationError(_("A organização precisa de um nome."))
        if nome != organizacao.nome:
            mudancas["nome"] = [organizacao.nome, nome]
        organizacao.nome = nome
        campos.append("nome")
    if cor is not None:
        nova = validar_cor(cor) if cor.strip() else ""
        if nova != organizacao.cor:
            mudancas["cor"] = [organizacao.cor, nova]
        organizacao.cor = nova
        campos.append("cor")
    if logo is not None:
        conteudo, tipo = validar_logo(logo)
        Logo.objects.update_or_create(organizacao=organizacao, defaults={"conteudo": conteudo, "tipo": tipo})
        # the logo's address carries the version and is cached for good, so a version is never reused
        organizacao.versao_do_logo = max(organizacao.versao_do_logo + 1, int(time.time()))
        campos.append("versao_do_logo")
        mudancas["logo"] = "novo"
    elif remover_logo and organizacao.versao_do_logo:
        Logo.objects.filter(organizacao=organizacao).delete()
        organizacao.versao_do_logo = 0
        campos.append("versao_do_logo")
        mudancas["logo"] = "removido"
    if campos:
        organizacao.save(update_fields=campos)
    if mudancas:
        registrar(organizacao, Acao.MARCA_ALTERADA, por, marca=mudancas)


def alterar_vocabulario(organizacao, vocabulario, *, por=None):
    """Sets the organization's words for "card" and "flow", {language: {key: word}}; an empty word goes back to the
    interface's own."""
    from .vocabulario import CHAVES, PADRAO

    novo = {}
    for idioma in PADRAO:
        termos = {chave: (vocabulario.get(idioma, {}).get(chave) or "").strip() for chave in CHAVES}
        termos = {chave: palavra for chave, palavra in termos.items() if palavra and palavra != PADRAO[idioma][chave]}
        if termos:
            novo[idioma] = termos
    antes = organizacao.vocabulario or {}
    if novo == antes:
        return
    mudancas = {}
    for idioma in PADRAO:
        de, para = antes.get(idioma, {}), novo.get(idioma, {})
        diferentes = {chave: [de.get(chave, ""), para.get(chave, "")] for chave in CHAVES if de.get(chave) != para.get(chave)}
        if diferentes:
            mudancas[idioma] = diferentes
    organizacao.vocabulario = novo
    organizacao.save(update_fields=["vocabulario"])
    registrar(organizacao, Acao.VOCABULARIO_ALTERADO, por, vocabulario=mudancas)


def escolher_recursos(organizacao, ligados, *, por=None):
    """Turns on the given core features (codes from organizacoes/recursos.py) and off the others."""
    from .recursos import CODIGOS

    ligados = set(ligados)
    desconhecidos = ligados - set(CODIGOS)
    if desconhecidos:
        raise ValidationError(_("Recurso desconhecido: %(codigos)s.") % {"codigos": ", ".join(sorted(desconhecidos))})
    desligados = sorted(set(CODIGOS) - ligados)
    antes = sorted(organizacao.recursos_desligados or [])
    if desligados == antes:
        return
    organizacao.recursos_desligados = desligados
    organizacao.save(update_fields=["recursos_desligados"])
    registrar(
        organizacao,
        Acao.RECURSOS_ALTERADOS,
        por,
        recursos_ligados=sorted(set(antes) - set(desligados)),
        recursos_desligados=sorted(set(desligados) - set(antes)),
    )


def escolher_modulos(organizacao, codigos, *, por=None):
    """Turns on the given modules of the organization's plan and turns off its other ones. The choices about modules
    outside the plan stay stored, for when the plan includes them again."""
    codigos = set(codigos)
    desconhecidos = codigos - {modulo.codigo for modulo in instalados()}
    if desconhecidos:
        raise ValidationError(_("Módulo desconhecido: %(codigos)s.") % {"codigos": ", ".join(sorted(desconhecidos))})
    do_plano = {modulo.codigo for modulo in disponiveis(organizacao)}
    if codigos - do_plano:
        raise ValidationError(
            _("Fora do plano da organização: %(codigos)s.") % {"codigos": ", ".join(sorted(codigos - do_plano))}
        )
    antes = {modulo.codigo for modulo in ligados(organizacao)}
    estado = {**organizacao.estado_dos_modulos, **{codigo: codigo in codigos for codigo in do_plano}}
    organizacao.estado_dos_modulos = dict(sorted(estado.items()))
    if codigos != antes:
        registrar(
            organizacao, Acao.MODULOS_ALTERADOS, por, ligados=sorted(codigos - antes), desligados=sorted(antes - codigos)
        )
    organizacao.save(update_fields=["estado_dos_modulos"])
