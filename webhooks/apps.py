from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo, Permissao


class WebhooksConfig(AppConfig):
    name = "webhooks"
    verbose_name = _("Webhooks")
    modulo = Modulo(
        codigo="webhooks",
        titulo=_("Webhooks"),
        descricao=_(
            "Avisa outros sistemas, com um POST assinado, quando um card é criado, editado, movido ou comentado, muda "
            "de status ou ganha ou conclui uma tarefa. O que falha é tentado de novo por até dois dias."
        ),
        paineis={"configuracoes": "webhooks/painel_das_configuracoes.html"},
        urls="webhooks.urls",
        # the deliveries carry the cards as the API shows them
        requer=("api",),
        permissoes=(
            Permissao("webhooks.gerenciar", _("Criar, alterar e apagar os webhooks da organização"), membros=False),
        ),
        ligado_por_padrao=False,
        periodicas=("webhooks.entrega.enviar_pendentes",),
    )

    def ready(self):
        from organizacoes import auditoria
        from trabalho import sinais

        from . import eventos

        for nome, receptor in eventos.RECEPTORES.items():
            getattr(sinais, nome).connect(receptor, dispatch_uid=f"webhooks.{nome}")
        auditoria.registrar_acoes(
            {
                "webhook_criado": (_("Webhook criado"), _("criou o webhook %(webhook)s")),
                "webhook_alterado": (_("Webhook alterado"), _("alterou o webhook %(webhook)s")),
                "webhook_apagado": (_("Webhook apagado"), _("apagou o webhook %(webhook)s")),
                "webhook_segredo": (_("Segredo de webhook trocado"), _("gerou outro segredo para o webhook %(webhook)s")),
                "webhook_desligado": (
                    _("Webhook desligado por falhas"),
                    _("desligou o webhook %(webhook)s depois de várias entregas que falharam"),
                ),
            }
        )
