from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo, Permissao


class RelatoriosConfig(AppConfig):
    name = "relatorios"
    verbose_name = _("Relatórios")
    modulo = Modulo(
        codigo="relatorios",
        titulo=_("Relatórios"),
        descricao=_(
            "O relatório de cada fluxo: quantos cards terminam por semana, quanto tempo levam do começo ao fim, quanto "
            "tempo ficam em cada coluna, o trabalho em andamento contra os limites e a comparação por líder, pessoa e "
            "tag, com download em Excel ou CSV."
        ),
        urls="relatorios.urls",
        paineis={"quadro": "relatorios/link_do_quadro.html"},
        permissoes=(Permissao("relatorios.ver", _("Ver os relatórios dos fluxos")),),
        por_fluxo=True,
    )
