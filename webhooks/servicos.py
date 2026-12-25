from django.db import transaction

from organizacoes import auditoria

from . import entrega, eventos
from .models import TESTE, Entrega, novo_segredo

MAXIMO_DE_WEBHOOKS = 20


@transaction.atomic
def salvar(form, por):
    """Creates or changes the webhook from its form."""
    webhook = form.save(commit=False)
    novo = webhook.pk is None
    webhook.fluxo_nome = webhook.fluxo.nome if webhook.fluxo else ""
    if novo:
        webhook.criado_por = por
    religado = not novo and webhook.ativo and "ativo" in form.changed_data
    if religado:
        webhook.motivo = ""
        webhook.falhas_seguidas = 0
    webhook.save()
    if not novo and not webhook.ativo and "ativo" in form.changed_data:
        entrega.desligar(webhook)
    auditoria.registrar(webhook.organizacao, "webhook_criado" if novo else "webhook_alterado", por, webhook=webhook.nome)
    return webhook


def apagar(webhook, por):
    webhook.delete()
    auditoria.registrar(webhook.organizacao, "webhook_apagado", por, webhook=webhook.nome)


def trocar_segredo(webhook, por):
    webhook.segredo = novo_segredo()
    webhook.save(update_fields=["segredo"])
    auditoria.registrar(webhook.organizacao, "webhook_segredo", por, webhook=webhook.nome)


def testar(webhook, por):
    """Sends a test delivery right away, once, and returns it with the result."""
    organizacao = webhook.organizacao
    teste = Entrega.objects.create(
        webhook=webhook,
        evento=TESTE,
        corpo=eventos.corpo(organizacao, TESTE, por, {"webhook": webhook.nome}),
    )
    return entrega.tentar(teste)


def reenviar(item):
    """Tries a failed delivery again now; if it fails, the attempts start over."""
    item.situacao = Entrega.Situacao.PENDENTE
    item.tentativas = 0
    item.save(update_fields=["situacao", "tentativas"])
    return entrega.tentar(item)
