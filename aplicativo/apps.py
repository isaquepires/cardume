from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class AplicativoConfig(AppConfig):
    name = "aplicativo"
    verbose_name = _("Aplicativo instalável")
    modulo = Modulo(
        codigo="aplicativo",
        titulo=_("Aplicativo instalável"),
        descricao=_(
            "Cada pessoa pode instalar o sistema no celular ou no computador, como um aplicativo com o nome, a cor e "
            "o ícone da organização, sem passar por loja de aplicativos."
        ),
        paineis={
            "cabeca": "aplicativo/cabeca.html",
            "menu_da_conta": "aplicativo/menu.html",
            "configuracoes": "aplicativo/painel_das_configuracoes.html",
        },
        urls="aplicativo.urls",
        urls_gerais="aplicativo.urls_gerais",
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {"aplicativo_configurado": (_("Aplicativo configurado"), _("mudou o nome ou o ícone do aplicativo"))}
        )
