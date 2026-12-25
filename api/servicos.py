"""Creating, checking and revoking API keys."""

import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from organizacoes import auditoria

from .models import ChaveDeApi

# "cdm_" tells a Cardume key apart in logs and secret scanners
INICIO = "cdm_"
CARACTERES_NO_PREFIXO = 12
# keep the time of last use at most this stale, so each request does not write to the database
PRECISAO_DO_ULTIMO_USO = timedelta(minutes=1)


def resumo(chave_em_texto):
    return hashlib.sha256(chave_em_texto.encode()).hexdigest()


@transaction.atomic
def criar_chave(organizacao, usuario, nome, *, somente_leitura=False, validade_em_dias=None):
    """Creates the key and returns (key, the key as text). The text is not stored: show it once."""
    texto = INICIO + secrets.token_urlsafe(30)
    chave = ChaveDeApi.objects.create(
        organizacao=organizacao,
        usuario=usuario,
        nome=nome.strip()[:80],
        prefixo=texto[:CARACTERES_NO_PREFIXO],
        hash=resumo(texto),
        somente_leitura=somente_leitura,
        expira_em=timezone.now() + timedelta(days=validade_em_dias) if validade_em_dias else None,
    )
    auditoria.registrar(organizacao, "api_chave_criada", usuario, chave=chave.nome)
    return chave, texto


def chave_ativa(texto):
    """The active key with this text, or None."""
    if not texto.startswith(INICIO):
        return None
    chave = (
        ChaveDeApi.objects.select_related("organizacao__plano", "usuario")
        .filter(hash=resumo(texto), revogada_em__isnull=True)
        .first()
    )
    if chave is None or chave.expirada:
        return None
    return chave


def marcar_uso(chave):
    agora = timezone.now()
    if chave.usada_em is None or agora - chave.usada_em > PRECISAO_DO_ULTIMO_USO:
        ChaveDeApi.objects.filter(pk=chave.pk).update(usada_em=agora)


def revogar_chave(chave, por):
    if chave.revogada_em is not None:
        return False
    chave.revogada_em = timezone.now()
    chave.revogada_por = por
    chave.save(update_fields=["revogada_em", "revogada_por"])
    auditoria.registrar(
        chave.organizacao, "api_chave_revogada", por, chave=chave.nome, dono=chave.usuario.nome_de_exibicao
    )
    return True


def revogar_chaves_da_conta_retomada(sender, usuario, **kwargs):
    """Whoever used the account before may have kept its keys."""
    for chave in ChaveDeApi.objects.filter(usuario=usuario, revogada_em=None).select_related("organizacao", "usuario"):
        revogar_chave(chave, None)


def apagar_chaves_de_quem_saiu(sender, instance, **kwargs):
    """A person who leaves an organization loses their keys there, so coming back does not bring them back to life."""
    ChaveDeApi.objects.filter(organizacao_id=instance.organizacao_id, usuario_id=instance.usuario_id).delete()


def dados_pessoais(usuario, organizacoes):
    return {
        "chaves_de_api": [
            {
                "organizacao": chave.organizacao.slug,
                "nome": chave.nome,
                "prefixo": chave.prefixo,
                "somente_leitura": chave.somente_leitura,
                "criada_em": chave.criada_em.isoformat(),
                "expira_em": chave.expira_em.isoformat() if chave.expira_em else None,
                "usada_em": chave.usada_em.isoformat() if chave.usada_em else None,
                "revogada_em": chave.revogada_em.isoformat() if chave.revogada_em else None,
            }
            for chave in ChaveDeApi.objects.filter(usuario=usuario, organizacao_id__in=organizacoes)
            .select_related("organizacao")
            .order_by("organizacao__slug", "pk")
        ]
    }
