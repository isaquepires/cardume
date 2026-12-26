from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class DiretorioConfig(AppConfig):
    name = "diretorio"
    verbose_name = _("Diretório da empresa")
    modulo = Modulo(
        codigo="diretorio",
        titulo=_("Diretório da empresa (SCIM)"),
        descricao=_(
            "O diretório da empresa (Microsoft Entra ID, Okta ou outro com SCIM 2.0) põe as pessoas na organização, "
            "mantém o nome e o e-mail delas em dia, dá o perfil de acesso pelos grupos e tira quem saiu da empresa."
        ),
        paineis={"configuracoes": "diretorio/painel_das_configuracoes.html"},
        urls="diretorio.urls",
        # the directory only speaks for the domains the organization confirmed there
        requer=("sso",),
        dados_pessoais="diretorio.servicos.dados_pessoais",
        ligado_por_padrao=False,
    )

    def ready(self):
        from organizacoes import auditoria
        from sso.sinais import entrada_sem_convite

        from . import servicos

        entrada_sem_convite.connect(servicos.barrar_quem_saiu, dispatch_uid="diretorio.quem_saiu")
        auditoria.registrar_acoes(
            {
                "diretorio_ligado": (_("Diretório da empresa ligado"), _("ligou o diretório da empresa")),
                "diretorio_chave": (
                    _("Chave do diretório trocada"),
                    _("gerou outra chave para o diretório da empresa"),
                ),
                "diretorio_desligado": (_("Diretório da empresa desligado"), _("desligou o diretório da empresa")),
                "diretorio_acesso": (
                    _("Perfil de quem entra pelo diretório"),
                    _("mudou o perfil de quem entra pelo diretório da empresa para %(perfil)s"),
                ),
                "diretorio_grupo": (
                    _("Perfil de um grupo do diretório"),
                    _("mudou o perfil do grupo %(grupo)s, do diretório da empresa, para %(perfil)s"),
                ),
                "diretorio_email": (
                    _("E-mail trocado pelo diretório"),
                    _("trocou o e-mail de %(pessoa)s de %(antes)s para %(depois)s, pelo diretório da empresa"),
                ),
            }
        )
