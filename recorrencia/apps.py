from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class RecorrenciaConfig(AppConfig):
    name = "recorrencia"
    verbose_name = _("Tarefas recorrentes")
    modulo = Modulo(
        codigo="recorrencia",
        titulo=_("Tarefas recorrentes"),
        descricao=_(
            "Tarefas que se repetem todo dia, toda semana, todo mês ou todo ano: quando uma é concluída, o Cardume "
            "cria a próxima, com o mesmo título, responsável e card, e o prazo seguinte."
        ),
        paineis={
            "tarefa": "recorrencia/painel_da_tarefa.html",
            "apagar_tarefa": "recorrencia/ao_apagar_a_tarefa.html",
            "virar_card": "recorrencia/ao_virar_card.html",
        },
        urls="recorrencia.urls",
        preparar_tarefas="recorrencia.servicos.preparar_tarefas",
    )

    def ready(self):
        from trabalho import sinais

        from . import servicos

        sinais.tarefa_concluida.connect(servicos.tarefa_concluida, dispatch_uid="recorrencia.tarefa_concluida")
