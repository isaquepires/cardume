from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class SinalizacaoConfig(AppConfig):
    name = "sinalizacao"
    verbose_name = _("Sinais de cor")
    modulo = Modulo(
        codigo="sinalizacao",
        titulo=_("Sinais de cor"),
        descricao=_(
            "Os cards do quadro ficam amarelos ou vermelhos quando o prazo está chegando, quando ficam parados ou "
            "quando passam muito do tempo previsto da coluna, com o motivo escrito no card."
        ),
        paineis={"card": "sinalizacao/painel_do_card.html", "configurar_fluxo": "sinalizacao/painel_do_fluxo.html"},
        urls="sinalizacao.urls",
        por_fluxo=True,
        sinais_de_cor="sinalizacao.regras.sinais_de_cor",
        exportar_fluxo="sinalizacao.servicos.exportar_fluxo",
        importar_fluxo="sinalizacao.servicos.importar_fluxo",
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {"sinais_alterados": (_("Sinais de cor alterados"), _("mudou os sinais de cor de %(fluxo)s"))}
        )
