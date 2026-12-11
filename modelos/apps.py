from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class ModelosConfig(AppConfig):
    name = "modelos"
    verbose_name = _("Modelos de fluxo")
    modulo = Modulo(
        codigo="modelos",
        titulo=_("Modelos de fluxo"),
        descricao=_(
            "Fluxos prontos para começar (vendas, projetos, atendimento, conteúdo, recrutamento, implantação) e os "
            "que a organização salvar a partir dos seus fluxos, com as colunas, os limites e os tempos previstos."
        ),
        paineis={"novo_fluxo": "modelos/painel_do_novo_fluxo.html", "configurar_fluxo": "modelos/painel_do_fluxo.html"},
        urls="modelos.urls",
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {
                "modelo_salvo": (_("Modelo de fluxo salvo"), _("salvou %(fluxo)s como o modelo %(modelo)s")),
                "modelo_apagado": (_("Modelo de fluxo apagado"), _("apagou o modelo de fluxo %(modelo)s")),
            }
        )
