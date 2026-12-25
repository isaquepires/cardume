from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo, Permissao


class ApiConfig(AppConfig):
    name = "api"
    verbose_name = _("API")
    modulo = Modulo(
        codigo="api",
        titulo=_("API"),
        descricao=_(
            "Uma API REST para outros sistemas lerem e mudarem os fluxos, cards, comentários e tarefas, com chaves de "
            "acesso que cada pessoa cria e que agem com o acesso dela."
        ),
        paineis={
            "configuracoes": "api/painel_das_configuracoes.html",
            "menu_da_conta": "api/menu.html",
        },
        urls="api.urls",
        permissoes=(
            Permissao("api.usar", _("Criar chaves de API e usar a API com o próprio acesso")),
        ),
        # an integration is a deliberate choice: whoever needs one turns the module on
        ligado_por_padrao=False,
        dados_pessoais="api.servicos.dados_pessoais",
    )

    def ready(self):
        from django.db.models.signals import post_delete

        from contas.sinais import conta_retomada
        from organizacoes import auditoria
        from organizacoes.models import Membro

        from . import servicos

        auditoria.registrar_acoes(
            {
                "api_chave_criada": (_("Chave de API criada"), _("criou a chave de API %(chave)s")),
                "api_chave_revogada": (_("Chave de API revogada"), _("revogou a chave de API %(chave)s, de %(dono)s")),
            }
        )
        post_delete.connect(servicos.apagar_chaves_de_quem_saiu, sender=Membro, dispatch_uid="api_chaves_de_quem_saiu")
        conta_retomada.connect(servicos.revogar_chaves_da_conta_retomada, dispatch_uid="api_conta_retomada")
