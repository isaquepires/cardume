from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import ItemDeMenu, Modulo, Permissao


class FormulariosConfig(AppConfig):
    name = "formularios"
    verbose_name = _("Formulários")
    modulo = Modulo(
        codigo="formularios",
        titulo=_("Formulários"),
        descricao=_(
            "Páginas com perguntas, públicas ou só para a equipe, cujas respostas viram cards numa coluna de um "
            "fluxo: pedidos de orçamento, solicitações internas, inscrições."
        ),
        menu=(
            ItemDeMenu(
                _("Formulários"),
                "formularios:lista",
                icone="M6 4h12v16H6zM9 9h6M9 12.5h6M9 16h3.5",
            ),
        ),
        paineis={"configurar_fluxo": "formularios/painel_do_fluxo.html"},
        urls="formularios.urls",
        exportar_fluxo="formularios.servicos.exportar_fluxo",
        importar_fluxo="formularios.servicos.importar_fluxo",
        permissoes=(Permissao("formularios.gerenciar", _("Criar e alterar formulários e ver as respostas")),),
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {
                "formulario_criado": (_("Formulário criado"), _("criou o formulário %(formulario)s em %(fluxo)s")),
                "formulario_alterado": (_("Formulário alterado"), _("alterou o formulário %(formulario)s em %(fluxo)s")),
                "formulario_apagado": (_("Formulário apagado"), _("apagou o formulário %(formulario)s")),
                "respostas_exportadas": (_("Respostas exportadas"), _("exportou as respostas do formulário %(formulario)s")),
            }
        )
