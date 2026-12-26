"""Who comes in with the company's account, and when an organization asks for it."""

import time

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from contas.sinais import conta_retomada
from modulos.registro import ligado
from organizacoes import auditoria
from organizacoes import servicos as organizacoes
from organizacoes.models import Convite, Membro

from . import dominios
from .identidade import EntradaRecusada
from .models import ContaDaEmpresa, Dominio, Vinculo
from .sinais import entrada_sem_convite

# the session remembers, by organization, when the person last came in with the company's account
SESSAO = "sso"
# where it is required, a page opened after RENOVAR_APOS goes through the provider again, which usually answers without
# asking anything; what a page already open sends still goes through until VALE_POR, so nobody loses a form
RENOVAR_APOS = 12 * 60 * 60
VALE_POR = 24 * 60 * 60


# Setup


@transaction.atomic
def salvar_conta(form, por):
    """Saves the provider's setup. A change of provider or client drops the links to its people (the identifiers are
    others) and turns the sign-in off until it is tested again; a new secret does not."""
    conta = form.save(commit=False)
    nova = conta.pk is None
    if nova or {"emissor", "cliente"} & set(form.changed_data) or form.emissor_mudou:
        conta.testada_em = None
        conta.ativa = conta.obrigatoria = False
        if not nova:
            conta.vinculos.all().delete()
    conta.save()
    auditoria.registrar(conta.organizacao, "sso_conta_salva", por, provedor=conta.nome_do_provedor)
    return conta


@transaction.atomic
def salvar_opcoes(form, por):
    antes = ContaDaEmpresa.objects.get(pk=form.instance.pk)
    conta = form.save()
    if conta.ativa != antes.ativa:
        auditoria.registrar(conta.organizacao, "sso_ligado" if conta.ativa else "sso_desligado", por)
    if conta.obrigatoria != antes.obrigatoria:
        auditoria.registrar(
            conta.organizacao, "sso_obrigatorio" if conta.obrigatoria else "sso_deixou_de_ser_obrigatorio", por
        )
    if (conta.entrada_automatica, conta.valor_do_acesso) != (antes.entrada_automatica, antes.valor_do_acesso):
        auditoria.registrar(conta.organizacao, "sso_entrada_automatica", por)
    return conta


@transaction.atomic
def apagar_conta(conta, por):
    organizacao, provedor = conta.organizacao, conta.nome_do_provedor
    conta.delete()
    auditoria.registrar(organizacao, "sso_conta_apagada", por, provedor=provedor)


def registrar_teste(conta):
    conta.testada_em = timezone.now()
    conta.save(update_fields=["testada_em"])


# Signing in


def conta_ativa(organizacao):
    """The organization's provider, when people can sign in through it."""
    if organizacao is None or not ligado(organizacao, "sso"):
        return None
    return ContaDaEmpresa.objects.filter(organizacao=organizacao, ativa=True).select_related("organizacao").first()


def conta_do_email(email):
    """The provider where the company of this email has its accounts, for someone who does not know its page."""
    dominio = (
        Dominio.objects.filter(nome=dominios.do_email(email), confirmado_em__isnull=False)
        .select_related("organizacao__plano")
        .first()
    )
    return conta_ativa(dominio.organizacao) if dominio else None


def conferir_dominio(conta, identidade):
    if dominios.do_email(identidade.email) not in conta.dominios:
        raise EntradaRecusada(
            _("O domínio do e-mail %(email)s não é um dos confirmados em %(organizacao)s.")
            % {"email": identidade.email, "organizacao": conta.organizacao.nome}
        )


@transaction.atomic
def receber(conta, identidade):
    """The Cardume account of the person the provider vouches for, in the organization: the one already linked, the
    one with their email, or a new one. Returns it and whether its old password was turned off."""
    organizacao = conta.organizacao
    conferir_dominio(conta, identidade)
    usuario = _ja_vinculado(conta, identidade)
    vinculado = usuario is not None
    if usuario is None:
        usuario = get_user_model().objects.filter(email__iexact=identidade.email).first()
        if usuario is not None and conta.vinculos.filter(usuario=usuario).exists():
            # the address went to someone else in the company, who must not inherit the first person's account
            raise EntradaRecusada(
                _(
                    "O e-mail %(email)s já entrou aqui com outra conta da empresa. Peça a um administrador de "
                    "%(organizacao)s para tirar essa pessoa da organização antes."
                )
                % {"email": identidade.email, "organizacao": organizacao.nome}
            )
        if (
            EmailAddress.objects.filter(email__iexact=identidade.email, verified=True)
            .exclude(user=usuario)
            .exists()
        ):
            raise EntradaRecusada(
                _("O e-mail %(email)s está em outra conta, como endereço extra. Entre nela e tire o e-mail de lá antes.")
                % {"email": identidade.email}
            )
    if usuario is not None and not usuario.is_active:
        raise EntradaRecusada(_("Esta conta está desativada."))
    if usuario is not None and (usuario.is_staff or usuario.is_superuser):
        # it reaches every organization, so no single organization's provider can open it
        raise EntradaRecusada(_("Esta conta administra a instalação e só entra com e-mail e senha."))

    membro = Membro.objects.filter(organizacao=organizacao, usuario=usuario).first() if usuario else None
    convite = Convite.objects.pendentes().filter(organizacao=organizacao, email=identidade.email).first()
    if membro is None and convite is None and not conta.entrada_automatica:
        raise EntradaRecusada(
            _("Você ainda não faz parte de %(organizacao)s. Peça um convite a um administrador.")
            % {"organizacao": organizacao.nome}
        )

    senha_desligada = False
    if usuario is None:
        usuario = get_user_model().objects.create_user(identidade.email, nome=identidade.nome)
        EmailAddress.objects.create(user=usuario, email=usuario.email, verified=True, primary=True)
    elif not vinculado:
        senha_desligada = confirmar_dono(usuario)
    if identidade.nome and not usuario.nome:
        usuario.nome = identidade.nome
        usuario.save(update_fields=["nome"])
    if membro is None:
        if convite is not None and convite.email == usuario.email.lower():
            organizacoes.aceitar_convite(convite, usuario)
        elif conta.entrada_automatica:
            entrada_sem_convite.send(sender=ContaDaEmpresa, conta=conta, usuario=usuario)
            organizacoes.adicionar_membro(organizacao, usuario.email, conta.valor_do_acesso)
        else:
            raise EntradaRecusada(_("Este convite é para outro e-mail."))
    Vinculo.objects.update_or_create(
        conta=conta, usuario=usuario, defaults={"identificador": identidade.identificador, "usado_em": timezone.now()}
    )
    return usuario, senha_desligada


def _ja_vinculado(conta, identidade):
    vinculo = conta.vinculos.select_related("usuario").filter(identificador=identidade.identificador).first()
    if vinculo is None:
        return None
    if dominios.do_email(vinculo.usuario.email) not in conta.dominios:
        # the person moved their Cardume account to an email outside the company: it is no longer the company's
        vinculo.delete()
        return None
    return vinculo.usuario


def confirmar_dono(usuario):
    """The company says the email is this person's. When the account never confirmed it, someone else may have opened
    the account with that email to wait for them: the password, the other emails that could open it and whatever
    else gives access to it (API keys...) go away. Returns whether a password was turned off."""
    if usuario.email_confirmado:
        return False
    EmailAddress.objects.filter(user=usuario).delete()
    EmailAddress.objects.create(user=usuario, email=usuario.email, verified=True, primary=True)
    tinha_senha = usuario.has_usable_password()
    # this also ends the sessions open with the old password
    usuario.set_unusable_password()
    usuario.save(update_fields=["password"])
    conta_retomada.send(sender=type(usuario), usuario=usuario)
    return tinha_senha


def apagar_vinculo_de_quem_saiu(sender, instance, **kwargs):
    """Whoever leaves the organization is no longer linked to its provider."""
    Vinculo.objects.filter(conta__organizacao_id=instance.organizacao_id, usuario_id=instance.usuario_id).delete()


# Requiring it


def marcar_sessao(request, organizacao):
    request.session[SESSAO] = {**request.session.get(SESSAO, {}), str(organizacao.pk): int(time.time())}


def precisa_entrar(request, membro):
    """Whether this session must come in with the company's account before seeing the organization. Admins never do,
    so a broken provider cannot lock everyone out; nor do people whose email is not the company's (guests)."""
    if membro.e_admin or membro.usuario.is_staff:
        return False
    conta = ContaDaEmpresa.objects.filter(organizacao=membro.organizacao, ativa=True, obrigatoria=True).first()
    if conta is None or dominios.do_email(membro.usuario.email) not in conta.dominios:
        return False
    idade = int(time.time()) - request.session.get(SESSAO, {}).get(str(membro.organizacao_id), 0)
    abre_uma_pagina = request.method == "GET" and not request.headers.get("HX-Request")
    return idade >= (RENOVAR_APOS if abre_uma_pagina else VALE_POR)


def dados_pessoais(usuario, organizacoes):
    return {
        "contas_da_empresa": [
            {
                "organizacao": vinculo.conta.organizacao.slug,
                "provedor": vinculo.conta.nome_do_provedor,
                "identificador": vinculo.identificador,
                "ligada_em": vinculo.criado_em.isoformat(),
                "usada_em": vinculo.usado_em.isoformat() if vinculo.usado_em else None,
            }
            for vinculo in Vinculo.objects.filter(usuario=usuario, conta__organizacao_id__in=organizacoes)
            .select_related("conta__organizacao")
            .order_by("conta__organizacao__slug")
        ]
    }
