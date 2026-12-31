from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class CamposConfig(AppConfig):
    name = "campos"
    verbose_name = _("Campos personalizados")
    modulo = Modulo(
        codigo="campos",
        titulo=_("Campos personalizados"),
        descricao=_(
            "Campos que cada fluxo define para os seus cards, como valor da proposta, origem ou link dos arquivos: "
            "texto, número, data, listas de opções, sim ou não, link ou uma pessoa. Os marcados aparecem no quadro."
        ),
        paineis={"card": "campos/painel_do_card.html", "configurar_fluxo": "campos/painel_do_fluxo.html"},
        urls="campos.urls",
        respostas_de_formulario="campos.respostas.receptor",
        por_fluxo=True,
        detalhes_da_capa="campos.regras.detalhes_da_capa",
        resumos_das_colunas="campos.regras.resumos_das_colunas",
        dados_pessoais="campos.regras.dados_pessoais",
        exportar_fluxo="campos.servicos.exportar_fluxo",
        importar_fluxo="campos.servicos.importar_fluxo",
        copiar_card="campos.servicos.copiar_card",
        busca="campos.regras.buscar",
        destinos_de_importacao="campos.importacao.destinos",
        acoes_de_automacao=("campos.automacao.acao",),
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {
                "campo_criado": (_("Campo criado"), _("criou o campo %(campo)s em %(fluxo)s")),
                "campo_alterado": (_("Campo alterado"), _("alterou o campo %(campo)s em %(fluxo)s")),
                "campo_apagado": (_("Campo apagado"), _("apagou o campo %(campo)s em %(fluxo)s")),
            }
        )
