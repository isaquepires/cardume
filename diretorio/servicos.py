"""What the company's directory does in the organization: brings people in, keeps their name and email up to date,
takes them out, and gives them a profile through its groups.

The limits: it only speaks for people whose email is in a domain the organization proved to own (the `sso` module's),
never makes an admin nor changes one's profile, and never takes out the last one."""

import hashlib
import secrets
from datetime import timedelta

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from modulos.registro import ligado
from organizacoes import auditoria
from organizacoes import servicos as organizacoes
from organizacoes.models import Convite, Membro
from sso.dominios import do_email
from sso.identidade import EntradaRecusada
from sso.models import Dominio
from sso.servicos import confirmar_dono

from . import protocolo
from .models import Diretorio, Grupo, Pessoa
from .protocolo import Erro

# tells this key apart from the API's ("cdm_") in logs and secret scanners
INICIO = "cdmdir_"
CARACTERES_NO_PREFIXO = 14
PRECISAO_DO_ULTIMO_USO = timedelta(minutes=1)


# The connection


def do(organizacao):
    """The organization's directory, or None when it is not connected."""
    return Diretorio.objects.filter(organizacao=organizacao).select_related("organizacao", "perfil", "chave_criada_por").first()


def _resumo(texto):
    return hashlib.sha256(texto.encode()).hexdigest()


@transaction.atomic
def gerar_chave(organizacao, por):
    """Connects the directory, or changes its key, and returns (directory, the key as text). The old key stops working
    right away, and the new one is not stored: show it once."""
    if not Dominio.confirmados(organizacao.pk):
        raise ValidationError(_("Confirme um domínio da empresa antes."))
    texto = INICIO + secrets.token_urlsafe(32)
    diretorio, novo = Diretorio.objects.update_or_create(
        organizacao=organizacao,
        defaults={
            "prefixo": texto[:CARACTERES_NO_PREFIXO],
            "hash": _resumo(texto),
            "chave_criada_em": timezone.now(),
            "chave_criada_por": por,
            "usado_em": None,
        },
    )
    auditoria.registrar(organizacao, "diretorio_ligado" if novo else "diretorio_chave", por)
    return diretorio, texto


def da_chave(texto):
    """The directory with this key, or None."""
    if not texto.startswith(INICIO):
        return None
    return Diretorio.objects.select_related("organizacao__plano", "perfil").filter(hash=_resumo(texto)).first()


def marcar_uso(diretorio):
    agora = timezone.now()
    if diretorio.usado_em is None or agora - diretorio.usado_em > PRECISAO_DO_ULTIMO_USO:
        Diretorio.objects.filter(pk=diretorio.pk).update(usado_em=agora)


@transaction.atomic
def desligar(diretorio, por):
    """Forgets the directory. Its people stay in the organization, with the profiles they have."""
    organizacao = diretorio.organizacao
    diretorio.delete()
    auditoria.registrar(organizacao, "diretorio_desligado", por)


@transaction.atomic
def mudar_acesso(diretorio, acesso, por):
    """The profile of who comes in from now on."""
    antes = diretorio.valor_do_acesso
    diretorio.papel, diretorio.perfil = organizacoes.ler_acesso(diretorio.organizacao, acesso)
    diretorio.save(update_fields=["papel", "perfil"])
    if diretorio.valor_do_acesso != antes:
        auditoria.registrar(diretorio.organizacao, "diretorio_acesso", por, perfil=nome_do_acesso(diretorio))


@transaction.atomic
def mudar_acesso_do_grupo(grupo, acesso, por):
    """The profile the group gives its people ("" for none), which they get right away."""
    diretorio = _travar(grupo.diretorio)
    if acesso == grupo.valor_do_acesso:
        return
    grupo.papel, grupo.perfil = organizacoes.ler_acesso(diretorio.organizacao, acesso) if acesso else ("", None)
    grupo.save(update_fields=["papel", "perfil"])
    auditoria.registrar(
        diretorio.organizacao, "diretorio_grupo", por, grupo=grupo.nome, perfil=nome_do_acesso(grupo) or "—"
    )
    _ajustar_acessos(diretorio, grupo.pessoas.all())


def nome_do_acesso(dono):
    """The name of the profile a directory or group gives."""
    return dono.perfil.nome if dono.perfil_id else str(dict(Membro.Papel.choices).get(dono.papel, ""))


def _travar(diretorio):
    """Directories send several requests at once; the changes of one organization go one at a time."""
    Diretorio.objects.select_for_update().get(pk=diretorio.pk)
    return diretorio


# Finding people


def _membros(diretorio):
    return Membro.objects.filter(organizacao_id=diretorio.organizacao_id)


def usuarios(diretorio):
    """The accounts the directory may see: the ones it brought in, and the members with an email of the company. Guests
    and clients with emails of other places are none of its business."""
    da_empresa = Q(pk__in=[])
    for dominio in Dominio.confirmados(diretorio.organizacao_id):
        da_empresa |= Q(email__iendswith=f"@{dominio}")
    return (
        get_user_model()
        .objects.filter(Q(pk__in=diretorio.pessoas.values("usuario")) | da_empresa & Q(pk__in=_membros(diretorio).values("usuario")))
        .order_by("pk")
    )


def filtrar_usuarios(diretorio, termos):
    """The visible accounts that match all the terms of a filter."""
    consulta = usuarios(diretorio)
    pessoas = diretorio.pessoas
    sem_registro = ~Q(pk__in=pessoas.values("usuario"))
    for nome, valor in termos:
        texto = str(valor)
        if nome == "username":
            condicao = Q(pk__in=pessoas.filter(nome_de_usuario__iexact=texto).values("usuario")) | (
                sem_registro & Q(email__iexact=texto)
            )
        elif nome in ("emails", "emails.value"):
            condicao = Q(pk__in=pessoas.filter(email__iexact=texto).values("usuario")) | (
                sem_registro & Q(email__iexact=texto)
            )
        elif nome == "externalid":
            condicao = Q(pk__in=pessoas.filter(id_externo=texto).values("usuario"))
        elif nome == "id":
            condicao = Q(pk=numero(texto))
        elif nome == "active":
            condicao = Q(pk__in=_membros(diretorio).values("usuario"))
            if texto.lower() != "true":
                condicao = ~condicao
        else:
            raise Erro(400, _("Não dá para filtrar pessoas por %(campo)s.") % {"campo": nome}, "invalidFilter")
        consulta = consulta.filter(condicao)
    return consulta


def numero(texto):
    """The account's number in an id, or 0, which nobody has."""
    return int(texto) if texto.isascii() and texto.isdigit() and len(texto) < 19 else 0


def usuario_do_id(diretorio, texto):
    usuario = usuarios(diretorio).filter(pk=numero(texto)).first()
    if usuario is None:
        raise Erro(404, _("Pessoa não encontrada."))
    return usuario


def _pessoa_de(diretorio, usuario):
    return diretorio.pessoas.filter(usuario=usuario).first() or _so_membro(diretorio, usuario)


def _so_membro(diretorio, usuario):
    """What the directory sees of a member it never touched."""
    emails = [{"value": usuario.email, "type": "work", "primary": True}]
    return Pessoa(
        diretorio=diretorio,
        usuario=usuario,
        nome_de_usuario=usuario.email,
        email=usuario.email,
        dados=protocolo.ler_pessoa({"userName": usuario.email, "displayName": usuario.nome, "emails": emails}),
    )


def descrever(diretorio, contas):
    """(account, Pessoa, membership or None) of each account, in the order given."""
    contas = list(contas)
    pks = [conta.pk for conta in contas]
    pessoas = {pessoa.usuario_id: pessoa for pessoa in diretorio.pessoas.filter(usuario__in=pks)}
    membros = {membro.usuario_id: membro for membro in _membros(diretorio).filter(usuario__in=pks)}
    return [
        (conta, pessoas.get(conta.pk) or _so_membro(diretorio, conta), membros.get(conta.pk)) for conta in contas
    ]


# Bringing people in, changing and taking them out


@transaction.atomic
def criar_pessoa(diretorio, dados):
    """Someone new in the directory. A member the directory did not know yet is the same person, not a duplicate."""
    _travar(diretorio)
    email = _email_da_empresa(diretorio, dados)
    usuario = get_user_model().objects.filter(email__iexact=email).first()
    if usuario is not None and diretorio.pessoas.filter(usuario=usuario).exists():
        raise _ja_existe(email)
    if usuario is None:
        _conferir_endereco_livre(email, None)
        usuario = get_user_model().objects.create_user(email, nome=_nome(dados))
        EmailAddress.objects.create(user=usuario, email=usuario.email, verified=True, primary=True)
    _gravar(Pessoa(diretorio=diretorio, usuario=usuario), dados)
    return usuario


@transaction.atomic
def mudar_pessoa(diretorio, usuario, dados=None, operacoes=None):
    """Puts other attributes in place of the person's (`dados`), or applies the operations of a PATCH to them. Without
    a word about "active", whoever is in stays in, and whoever is out stays out."""
    _travar(diretorio)
    pessoa = _pessoa_de(diretorio, usuario)
    if dados is None:
        dados = protocolo.mudar_pessoa(pessoa.dados, operacoes)
    dados.setdefault("active", _membros(diretorio).filter(usuario=usuario).exists())
    _gravar(pessoa, dados)


@transaction.atomic
def apagar_pessoa(diretorio, usuario):
    """The person left the directory: they leave the organization, and nothing of what it said about them is kept.
    Their account is theirs, and may be in other organizations."""
    _travar(diretorio)
    _tirar(diretorio, usuario)
    diretorio.pessoas.filter(usuario=usuario).delete()


def _gravar(pessoa, dados):
    diretorio, usuario = pessoa.diretorio, pessoa.usuario
    dados = dict(dados)
    ativa = dados.pop("active", True)
    nome_de_usuario = dados.get("userName", "")
    if not nome_de_usuario:
        raise protocolo.invalido(_("Falta o nome de usuário (userName)."))
    if diretorio.pessoas.filter(nome_de_usuario__iexact=nome_de_usuario).exclude(pk=pessoa.pk).exists():
        raise _ja_existe(nome_de_usuario)
    nome = _nome(dados)
    if ativa:
        email = _email_da_empresa(diretorio, dados)
        _atualizar_conta(diretorio, usuario, email, nome, pessoa.nome)
    else:
        # nothing else matters for who is leaving: a change of email must not hold it back
        email = pessoa.email or usuario.email
    pessoa.nome_de_usuario = nome_de_usuario
    pessoa.id_externo = dados.get("externalId", "")
    pessoa.email, pessoa.nome, pessoa.dados = email, nome, dados
    pessoa.save()
    if ativa:
        _por(diretorio, usuario)
        _ajustar_acessos(diretorio, [pessoa])
    else:
        _tirar(diretorio, usuario)


def _ja_existe(quem):
    return Erro(409, _("%(quem)s já existe.") % {"quem": quem}, "uniqueness")


def _nome(dados):
    partes = dados.get("name", {})
    nome = (
        dados.get("displayName")
        or partes.get("formatted")
        or " ".join(filter(None, [partes.get("givenName"), partes.get("familyName")]))
    )
    return " ".join(nome.split())[:150]


def _email_da_empresa(diretorio, dados):
    """The person's email: the main one, the work one or any other, or the user name, whichever is first in a domain
    the organization confirmed."""
    emails = sorted(
        dados.get("emails", []), key=lambda item: (not item.get("primary"), item.get("type", "").lower() != "work")
    )
    candidatos = [*(item["value"] for item in emails), dados.get("userName", "")]
    dominios = Dominio.confirmados(diretorio.organizacao_id)
    for candidato in candidatos:
        email = candidato.strip().lower()
        if do_email(email) in dominios and _parece_email(email):
            return email
    raise protocolo.invalido(
        _("%(email)s não é um e-mail de um domínio confirmado em %(organizacao)s.")
        % {"email": next(filter(None, candidatos), "—"), "organizacao": diretorio.organizacao.nome}
    )


def _parece_email(texto):
    try:
        get_user_model()._meta.get_field("email").run_validators(texto)
    except ValidationError:
        return False
    return True


def _conferir_endereco_livre(email, usuario):
    """Nobody else may have the address, not even as an extra one."""
    contas = get_user_model().objects.filter(email__iexact=email)
    enderecos = EmailAddress.objects.filter(email__iexact=email, verified=True)
    if usuario is not None:
        contas, enderecos = contas.exclude(pk=usuario.pk), enderecos.exclude(user=usuario)
    if contas.exists() or enderecos.exists():
        raise Erro(409, _("O e-mail %(email)s já está em outra conta.") % {"email": email}, "uniqueness")


def _atualizar_conta(diretorio, usuario, email, nome, nome_antes):
    """The account follows the directory's email and name while it is the company's: not after the person took it to an
    address of their own, nor when it runs the installation. A name the person chose stays."""
    if usuario.is_staff or usuario.is_superuser or do_email(usuario.email) not in Dominio.confirmados(diretorio.organizacao_id):
        return
    if nome and nome != usuario.nome and usuario.nome in ("", nome_antes):
        usuario.nome = nome
        usuario.save(update_fields=["nome"])
    antes = usuario.email
    if antes.lower() == email:
        return
    _conferir_endereco_livre(email, usuario)
    # still unconfirmed if it was: a new address proves nothing about who opened the account
    confirmado = usuario.email_confirmado
    usuario.email = email
    usuario.save(update_fields=["email"])
    # the old address may go to someone else in the company, who must not get a link to this account's password
    usuario.emailaddress_set.filter(email__iexact=antes).delete()
    usuario.emailaddress_set.filter(primary=True).update(primary=False)
    EmailAddress.objects.update_or_create(user=usuario, email=email, defaults={"verified": confirmado, "primary": True})
    auditoria.registrar(diretorio.organizacao, "diretorio_email", pessoa=usuario, antes=antes, depois=email)


def _por(diretorio, usuario):
    """Makes the person a member, if they are not one: with the profile of a pending invitation, or the directory's."""
    organizacao = diretorio.organizacao
    if _membros(diretorio).filter(usuario=usuario).exists():
        return
    if do_email(usuario.email) not in Dominio.confirmados(organizacao.pk):
        raise Erro(
            403,
            _(
                "A conta desta pessoa passou a usar um e-mail de fora da empresa. Ela precisa voltar ao e-mail da "
                "empresa ou entrar por um convite."
            ),
        )
    if not usuario.email_confirmado:
        if usuario.is_staff or usuario.is_superuser:
            raise Erro(403, _("Esta conta administra a instalação. Convide a pessoa pela página Pessoas."))
        # someone else may have opened the account with this email, waiting for whoever would be let in
        confirmar_dono(usuario)
    convite = Convite.objects.pendentes().filter(organizacao=organizacao, email=usuario.email.lower()).first()
    if convite is not None:
        organizacoes.aceitar_convite(convite, usuario)
    else:
        organizacoes.adicionar_membro(organizacao, usuario.email, diretorio.valor_do_acesso)


def _tirar(diretorio, usuario):
    membro = _membros(diretorio).select_related("organizacao", "usuario").filter(usuario=usuario).first()
    if membro is None:
        return
    try:
        organizacoes.remover_membro(membro)
    except ValidationError as erro:
        raise Erro(403, " ".join(erro.messages)) from None


# Groups


def grupo_do_id(diretorio, pk):
    grupo = filtrar_grupos(diretorio, [("id", pk)]).first()
    if grupo is None:
        raise Erro(404, _("Grupo não encontrado."))
    return grupo


def filtrar_grupos(diretorio, termos):
    consulta = diretorio.grupos.all()
    for nome, valor in termos:
        texto = str(valor)
        if nome == "displayname":
            consulta = consulta.filter(nome__iexact=texto)
        elif nome == "externalid":
            consulta = consulta.filter(id_externo=texto)
        elif nome == "id":
            try:
                consulta = consulta.filter(pk=texto)
            except ValidationError:
                consulta = consulta.none()
        elif nome in ("members", "members.value"):
            consulta = consulta.filter(pessoas__usuario=numero(texto))
        else:
            raise Erro(400, _("Não dá para filtrar grupos por %(campo)s.") % {"campo": nome}, "invalidFilter")
    return consulta


@transaction.atomic
def criar_grupo(diretorio, dados):
    _travar(diretorio)
    grupo = Grupo(diretorio=diretorio)
    _gravar_grupo(grupo, dados, set())
    return grupo


@transaction.atomic
def mudar_grupo(grupo, dados=None, operacoes=None):
    diretorio = _travar(grupo.diretorio)
    atuais = {str(pk) for pk in grupo.pessoas.values_list("usuario", flat=True)}
    if dados is None:
        dados = {"displayName": grupo.nome, "externalId": grupo.id_externo, "members": atuais}
        dados = protocolo.mudar_grupo(dados, operacoes)
    grupo.diretorio = diretorio
    _gravar_grupo(grupo, dados, atuais)


@transaction.atomic
def apagar_grupo(grupo):
    diretorio = _travar(grupo.diretorio)
    pessoas = list(grupo.pessoas.all())
    grupo.delete()
    _ajustar_acessos(diretorio, pessoas)


def _gravar_grupo(grupo, dados, atuais):
    diretorio = grupo.diretorio
    nome = dados.get("displayName", "")
    if not nome:
        raise protocolo.invalido(_("Falta o nome do grupo (displayName)."))
    if diretorio.grupos.filter(nome__iexact=nome).exclude(pk=grupo.pk).exists():
        raise _ja_existe(nome)
    grupo.nome, grupo.id_externo = nome, dados.get("externalId", "")
    grupo.save()
    entram, saem = dados["members"] - atuais, atuais - dados["members"]
    novas = _pessoas_dos_ids(diretorio, entram)
    antigas = list(diretorio.pessoas.filter(usuario__in=[numero(texto) for texto in saem]))
    grupo.pessoas.add(*novas)
    grupo.pessoas.remove(*antigas)
    if grupo.valor_do_acesso:
        _ajustar_acessos(diretorio, [*novas, *antigas])


def _pessoas_dos_ids(diretorio, ids):
    contas = list(usuarios(diretorio).filter(pk__in=[numero(texto) for texto in ids]))
    faltam = ids - {str(conta.pk) for conta in contas}
    if faltam:
        raise protocolo.invalido(_("Pessoas não encontradas: %(ids)s.") % {"ids": ", ".join(sorted(faltam)[:10])})
    pessoas = [pessoa for _conta, pessoa, _membro in descrever(diretorio, contas)]
    for pessoa in pessoas:
        if pessoa.pk is None:
            pessoa.save()
    return pessoas


def _ajustar_acessos(diretorio, pessoas):
    """Gives each person the profile of their groups: with more than one, the profile that allows the most. Whoever is
    left without such a group goes back to the profile of who comes in, unless an admin had chosen theirs. Admins are
    left alone: a group's name on the other side must not decide who runs the organization."""
    pessoas = {pessoa.pk: pessoa for pessoa in pessoas}
    pks, dos_grupos = list(pessoas), {}
    for grupo in diretorio.grupos.filter(pessoas__in=pks).exclude(papel="").select_related("perfil").distinct():
        if grupo.valor_do_acesso:
            for pk in grupo.pessoas.filter(pk__in=pks).values_list("pk", flat=True):
                dos_grupos.setdefault(pk, []).append(grupo)
    membros = _membros(diretorio).filter(usuario__in=[pessoa.usuario_id for pessoa in pessoas.values()])
    membros = {membro.usuario_id: membro for membro in membros.select_related("organizacao", "usuario", "perfil")}
    for pk, pessoa in pessoas.items():
        membro, grupos = membros.get(pessoa.usuario_id), dos_grupos.get(pk)
        if membro is None or membro.e_admin or not (grupos or pessoa.acesso_pelo_grupo):
            continue
        acesso = (
            max(grupos, key=lambda grupo: (len(grupo.permissoes), grupo.valor_do_acesso)).valor_do_acesso
            if grupos
            else diretorio.valor_do_acesso
        )
        if membro.valor_do_acesso != acesso:
            organizacoes.alterar_papel(membro, acesso)
        if pessoa.acesso_pelo_grupo != bool(grupos):
            pessoa.acesso_pelo_grupo = bool(grupos)
            Pessoa.objects.filter(pk=pk).update(acesso_pelo_grupo=bool(grupos))


# What the rest of Cardume asks


def barrar_quem_saiu(sender, conta, usuario, **kwargs):
    """Whoever the directory took out does not come back on their own through the company's sign-in."""
    if ligado(conta.organizacao, "diretorio") and Pessoa.objects.filter(
        diretorio__organizacao=conta.organizacao, usuario=usuario
    ).exists():
        raise EntradaRecusada(
            _("O diretório da empresa tirou você de %(organizacao)s. Fale com um administrador.")
            % {"organizacao": conta.organizacao.nome}
        )


def dados_pessoais(usuario, organizacoes):
    return {
        "diretorio_da_empresa": [
            {
                "organizacao": pessoa.diretorio.organizacao.slug,
                "nome_de_usuario": pessoa.nome_de_usuario,
                "identificador": pessoa.id_externo,
                "dados": pessoa.dados,
                "grupos": [grupo.nome for grupo in pessoa.grupos.all()],
                "criada_em": pessoa.criada_em.isoformat(),
                "alterada_em": pessoa.alterada_em.isoformat(),
            }
            for pessoa in Pessoa.objects.filter(usuario=usuario, diretorio__organizacao_id__in=organizacoes)
            .select_related("diretorio__organizacao")
            .prefetch_related("grupos")
            .order_by("diretorio__organizacao__slug")
        ]
    }
