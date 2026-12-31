import logging
import time
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from modulos.registro import disponiveis, instalados, ligados, requisitos

from . import permissoes
from .auditoria import Acao, registrar
from .marca import validar_cor, validar_logo
from .models import Convite, Equipe, Logo, Membro, Organizacao, Perfil, Plano

logger = logging.getLogger("cardume.convites")
DIAS_DO_CONVITE = 14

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


def ler_acesso(organizacao, valor):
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
    """Adds a person who already has a Cardume account to the organization. The caller knows the account is theirs
    (`email_confirmado`, or the company's provider said so); from an email someone typed, use `convidar`."""
    usuario = get_user_model().objects.filter(email__iexact=email.strip()).first()
    if usuario is None:
        raise ValidationError(
            _("Ninguém com esse e-mail tem conta no %(produto)s. Peça para a pessoa se cadastrar antes.")
            % {"produto": settings.MARCA_NOME}
        )
    papel, perfil = ler_acesso(organizacao, acesso)
    membro, criado = Membro.objects.get_or_create(
        organizacao=organizacao, usuario=usuario, defaults={"papel": papel, "perfil": perfil}
    )
    if not criado:
        raise ValidationError(_("%(pessoa)s já faz parte da organização.") % {"pessoa": usuario})
    registrar(organizacao, Acao.MEMBRO_ADICIONADO, por, pessoa=usuario, perfil=str(membro.acesso))
    return membro



@transaction.atomic
def convidar(organizacao, email, acesso=Membro.Papel.MEMBRO, *, por=None):
    """Adds the person right away when they have an account with a confirmed email; otherwise makes an invitation, or
    renews the one there is, valid for DIAS_DO_CONVITE days. An unconfirmed account may be someone else's, waiting for
    the invitation: only the link sent to the address tells. Returns the new member or the invitation; sending its
    email is up to the caller (`enviar_convite`), which knows the site's address."""
    email = email.strip().lower()
    usuario = get_user_model().objects.filter(email__iexact=email).first()
    if usuario is not None and (
        usuario.email_confirmado or Membro.objects.filter(organizacao=organizacao, usuario=usuario).exists()
    ):
        return adicionar_membro(organizacao, email, acesso, por=por)
    papel, perfil = ler_acesso(organizacao, acesso)
    convite, _criado = Convite.objects.update_or_create(
        organizacao=organizacao,
        email=email,
        defaults={
            "papel": papel,
            "perfil": perfil,
            "convidado_por": por if por is not None and por.is_authenticated else None,
            "expira_em": timezone.now() + timedelta(days=DIAS_DO_CONVITE),
        },
    )
    registrar(organizacao, Acao.CONVITE_ENVIADO, por, email=email, perfil=str(convite.acesso))
    return convite


def limpar_convites_vencidos():
    """Expired invitations go away, and with them the email of someone who never joined (the worker calls this)."""
    Convite.objects.filter(expira_em__lte=timezone.now()).delete()


def renovar_convite(convite, *, por=None):
    """Another DIAS_DO_CONVITE days, with the same link."""
    convite.expira_em = timezone.now() + timedelta(days=DIAS_DO_CONVITE)
    convite.save(update_fields=["expira_em"])
    registrar(convite.organizacao, Acao.CONVITE_ENVIADO, por, email=convite.email, perfil=str(convite.acesso))


def cancelar_convite(convite, *, por=None):
    convite.delete()
    registrar(convite.organizacao, Acao.CONVITE_CANCELADO, por, email=convite.email)


@transaction.atomic
def aceitar_convite(convite, usuario):
    """Makes the person a member with the invitation's profile and drops the invitation. Only for the invited email.

    Having the link does not confirm the email, because admins see the link too. But when the email is not confirmed,
    someone else may have opened the account and left addresses of their own in it, to get a new password later: those
    go away."""
    if convite.vencido:
        raise ValidationError(_("Este convite venceu. Peça um novo a quem convidou você."))
    if usuario.email.lower() != convite.email:
        raise ValidationError(_("Este convite é para outro e-mail."))
    if not usuario.email_confirmado:
        usuario.tirar_outros_enderecos()
    papel, perfil = convite.papel, convite.perfil
    if papel == Membro.Papel.PERSONALIZADO and perfil is None:
        papel = Membro.Papel.MEMBRO
    membro, criado = Membro.objects.get_or_create(
        organizacao=convite.organizacao, usuario=usuario, defaults={"papel": papel, "perfil": perfil}
    )
    convite.delete()
    if criado:
        registrar(convite.organizacao, Acao.MEMBRO_ADICIONADO, convite.convidado_por, pessoa=usuario, perfil=str(membro.acesso))
    return membro


def _enviar(assunto, modelo, contexto, para):
    """Sends an email now. A failure (the mail server down, a bad address) is logged and reported as False, so the
    action that asked for it still happens."""
    try:
        corpo = render_to_string(modelo, contexto)
        send_mail(assunto, corpo, None, [para])
    except Exception:
        logger.exception("[ERROR] could not send %s to %s", modelo, para)
        return False
    return True


def enviar_convite(convite, endereco):
    """The invitation's email, with its link (`endereco`, absolute)."""
    contexto = {
        "convite": convite,
        "endereco": endereco,
        "quem": convite.convidado_por.nome_de_exibicao if convite.convidado_por else None,
        "produto": settings.MARCA_NOME,
        "dias": DIAS_DO_CONVITE,
    }
    assunto = _("Convite para %(organizacao)s no %(produto)s") % {"organizacao": convite.organizacao.nome, "produto": settings.MARCA_NOME}
    return _enviar(assunto, "organizacoes/email/convite.txt", contexto, convite.email)


def avisar_entrada(membro, endereco, *, por=None):
    """Tells someone who already has an account that they joined the organization, with its address."""
    contexto = {
        "membro": membro,
        "endereco": endereco,
        "quem": por.nome_de_exibicao if por is not None and por.is_authenticated else None,
        "produto": settings.MARCA_NOME,
    }
    assunto = _("Você agora faz parte de %(organizacao)s") % {"organizacao": membro.organizacao.nome}
    return _enviar(assunto, "organizacoes/email/entrada.txt", contexto, membro.usuario.email)

def _sobra_um_admin(membro, novo_papel=None):
    if not membro.e_admin or novo_papel == Membro.Papel.ADMIN:
        return True
    outros = Membro.objects.filter(organizacao_id=membro.organizacao_id, papel=Membro.Papel.ADMIN).exclude(pk=membro.pk)
    return outros.exists()


def alterar_papel(membro, acesso, *, por=None):
    """Gives the member a built-in role or a custom profile (a value of opcoes_de_acesso)."""
    papel, perfil = ler_acesso(membro.organizacao, acesso)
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


@transaction.atomic
def salvar_equipe(organizacao, nome, pessoas, *, equipe=None, por=None):
    """Creates the team or, with `equipe`, changes its name and people. The log has a line for each person who comes in
    or leaves, since a team opens private flows."""
    nome, pessoas = " ".join(nome.split())[:60], {pessoa.pk: pessoa for pessoa in pessoas}
    if not nome:
        raise ValidationError(_("Dê um nome à equipe."))
    if organizacao.equipes.filter(nome__iexact=nome).exclude(pk=equipe.pk if equipe else None).exists():
        raise ValidationError(_("Já existe uma equipe com esse nome."))
    if organizacao.membros.filter(usuario__in=pessoas).count() != len(pessoas):
        raise ValidationError(_("Só pessoas da organização podem estar numa equipe."))
    if equipe is None:
        equipe = Equipe.objects.create(organizacao=organizacao, nome=nome)
        registrar(organizacao, Acao.EQUIPE_CRIADA, por, equipe=nome)
    elif equipe.nome != nome:
        antes, equipe.nome = equipe.nome, nome
        equipe.save(update_fields=["nome"])
        registrar(organizacao, Acao.EQUIPE_RENOMEADA, por, equipe=nome, nome_antes=antes)
    atuais = {pessoa.pk: pessoa for pessoa in equipe.pessoas.all()}
    equipe.pessoas.set(pessoas.values())
    for pk in pessoas.keys() - atuais.keys():
        registrar(organizacao, Acao.ENTROU_NA_EQUIPE, por, pessoa=pessoas[pk], equipe=nome)
    for pk in atuais.keys() - pessoas.keys():
        registrar(organizacao, Acao.SAIU_DA_EQUIPE, por, pessoa=atuais[pk], equipe=nome)
    return equipe


@transaction.atomic
def apagar_equipe(equipe, *, por=None):
    """Its people stay in the organization and on their cards; what they saw only through the team they no longer do."""
    equipe.delete()
    registrar(equipe.organizacao, Acao.EQUIPE_APAGADA, por, equipe=equipe.nome)


@transaction.atomic
def remover_membro(membro, *, por=None):
    if not _sobra_um_admin(membro):
        raise ValidationError(_("A organização precisa de pelo menos um administrador."))
    membro.delete()
    # coming back one day does not bring back what the teams opened
    Equipe.pessoas.through.objects.filter(equipe__organizacao=membro.organizacao, usuario=membro.usuario).delete()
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
    """Turns on the given modules of the organization's plan, and the modules they build on, and turns off its other
    ones. The choices about modules outside the plan stay stored, for when the plan includes them again."""
    codigos = set(codigos)
    desconhecidos = codigos - {modulo.codigo for modulo in instalados()}
    if desconhecidos:
        raise ValidationError(_("Módulo desconhecido: %(codigos)s.") % {"codigos": ", ".join(sorted(desconhecidos))})
    codigos |= {outro for codigo in list(codigos) for outro in requisitos(codigo)}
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
