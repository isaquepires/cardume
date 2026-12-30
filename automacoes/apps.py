from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo, Permissao


class AutomacoesConfig(AppConfig):
    name = "automacoes"
    verbose_name = _("Automações")
    modulo = Modulo(
        codigo="automacoes",
        titulo=_("Automações"),
        descricao=_(
            "Regras nas colunas dos fluxos: quando um card entra, sai ou tem tarefas concluídas, depois de um "
            "tempo e se as condições valem, o Cardume move, vincula, muda o status, põe tags, cria tarefas, avisa o cliente e mais."
        ),
        paineis={
            "quadro": "automacoes/link_do_quadro.html",
            "configurar_fluxo": "automacoes/painel_do_fluxo.html",
            "configuracoes": "automacoes/painel_das_configuracoes.html",
        },
        urls="automacoes.urls",
        por_fluxo=True,
        permissoes=(Permissao("automacoes.configurar", _("Criar e alterar as automações dos fluxos que vê")),),
        periodicas=("automacoes.motor.rodar_agendadas",),
        exportar_fluxo="automacoes.servicos.exportar_fluxo",
        importar_fluxo="automacoes.servicos.importar_fluxo",
    )

    def ready(self):
        from organizacoes import auditoria

        from . import motor

        motor.conectar()
        auditoria.registrar_acoes(
            {
                "automacao_criada": (_("Automação criada"), _("criou a automação %(automacao)s em %(fluxo)s")),
                "automacao_alterada": (_("Automação alterada"), _("alterou a automação %(automacao)s em %(fluxo)s")),
                "horario_de_trabalho": (_("Horário de trabalho alterado"), _("alterou o horário de trabalho das automações")),
                "automacao_apagada": (_("Automação apagada"), _("apagou a automação %(automacao)s em %(fluxo)s")),
            }
        )
