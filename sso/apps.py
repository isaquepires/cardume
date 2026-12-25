from django.apps import AppConfig
from django.db.models.signals import post_delete
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class SsoConfig(AppConfig):
    name = "sso"
    verbose_name = _("Conta da empresa")
    modulo = Modulo(
        codigo="sso",
        titulo=_("Entrada com a conta da empresa"),
        descricao=_(
            "As pessoas entram com a conta que já têm na empresa (Google Workspace, Microsoft Entra ID ou outro "
            "provedor OpenID Connect ou SAML), sem outra senha. Dá para exigir essa entrada e para aceitar sem convite quem é "
            "da empresa."
        ),
        paineis={"configuracoes": "sso/painel_das_configuracoes.html"},
        urls="sso.urls",
        urls_gerais="sso.urls_gerais",
        entradas="sso.views.entradas",
        conferir_entrada="sso.views.conferir_entrada",
        dados_pessoais="sso.servicos.dados_pessoais",
        ligado_por_padrao=False,
    )

    def ready(self):
        from organizacoes import auditoria
        from organizacoes.models import Membro

        from . import servicos

        post_delete.connect(servicos.apagar_vinculo_de_quem_saiu, sender=Membro, dispatch_uid="sso.quem_saiu")
        auditoria.registrar_acoes(
            {
                "sso_conta_salva": (
                    _("Conta da empresa configurada"),
                    _("salvou a configuração da conta da empresa (%(provedor)s)"),
                ),
                "sso_conta_apagada": (
                    _("Conta da empresa apagada"),
                    _("apagou a configuração da conta da empresa (%(provedor)s)"),
                ),
                "sso_ligado": (_("Entrada com a conta da empresa ligada"), _("ligou a entrada com a conta da empresa")),
                "sso_desligado": (
                    _("Entrada com a conta da empresa desligada"),
                    _("desligou a entrada com a conta da empresa"),
                ),
                "sso_obrigatorio": (_("Conta da empresa exigida"), _("passou a exigir a conta da empresa")),
                "sso_deixou_de_ser_obrigatorio": (
                    _("Conta da empresa não mais exigida"),
                    _("deixou de exigir a conta da empresa"),
                ),
                "sso_entrada_automatica": (
                    _("Entrada sem convite alterada"),
                    _("mudou a entrada sem convite de quem usa a conta da empresa"),
                ),
                "sso_dominio_confirmado": (_("Domínio confirmado"), _("confirmou o domínio %(dominio)s")),
                "sso_dominio_perdido": (
                    _("Domínio passou a outra organização"),
                    _("tirou o domínio %(dominio)s, que outra organização confirmou no DNS"),
                ),
                "sso_dominio_apagado": (_("Domínio apagado"), _("apagou o domínio %(dominio)s")),
            }
        )
