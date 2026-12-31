from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class ModelosConfig(AppConfig):
    name = "modelos"
    verbose_name = _("Modelos e kits de uso")
    modulo = Modulo(
        codigo="modelos",
        titulo=_("Modelos e kits de uso"),
        descricao=_(
            "Fluxos prontos para começar, com colunas, campos, automações e sinais de cor, e os que a organização "
            "salvar a partir dos seus fluxos; e kits que ligam os módulos certos e criam os fluxos de um tipo de "
            "trabalho de uma vez. E grupos de tarefas prontos, para pôr num card de uma vez."
        ),
        paineis={
            "novo_fluxo": "modelos/painel_do_novo_fluxo.html",
            "configurar_fluxo": "modelos/painel_do_fluxo.html",
            "configuracoes": "modelos/painel_das_configuracoes.html",
            "painel": "modelos/painel_inicial.html",
            "novo_grupo": "modelos/painel_do_novo_grupo.html",
            "grupo_de_tarefas": "modelos/painel_do_grupo.html",
        },
        acoes_de_automacao=("modelos.automacao.acao",),
        urls="modelos.urls",
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {
                "modelo_salvo": (_("Modelo de fluxo salvo"), _("salvou %(fluxo)s como o modelo %(modelo)s")),
                "modelo_apagado": (_("Modelo de fluxo apagado"), _("apagou o modelo de fluxo %(modelo)s")),
                "grupo_pronto_salvo": (_("Grupo de tarefas pronto salvo"), _("salvou o grupo de tarefas pronto %(grupo)s")),
                "grupo_pronto_apagado": (_("Grupo de tarefas pronto apagado"), _("apagou o grupo de tarefas pronto %(grupo)s")),
                "kit_aplicado": (_("Kit de uso aplicado"), _("aplicou o kit de uso %(kit)s")),
            }
        )
