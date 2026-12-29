from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo, Permissao


class HorasConfig(AppConfig):
    name = "horas"
    verbose_name = _("Registro de horas")
    modulo = Modulo(
        codigo="horas",
        titulo=_("Registro de horas"),
        descricao=_(
            "O tempo que cada pessoa trabalhou em cada card, digitado ou com um cronômetro; as horas previstas do "
            "card; a folha de horas da semana de cada pessoa e as horas da equipe por card e por pessoa, em Excel ou CSV."
        ),
        paineis={
            "card": "horas/painel_do_card.html",
            "apagar_card": "horas/ao_apagar_o_card.html",
            "painel_colunas": "horas/painel_do_painel.html",
            "quadro": "horas/link_do_quadro.html",
            "menu_da_conta": "horas/menu.html",
        },
        urls="horas.urls",
        copiar_card="horas.servicos.copiar_card",
        permissoes=(
            Permissao("horas.ver", _("Ver as horas registradas nos cards")),
            Permissao("horas.registrar", _("Registrar as próprias horas")),
            Permissao(
                "horas.gerenciar", _("Ver as horas de cada pessoa e corrigir as horas de outras pessoas"), membros=False
            ),
        ),
        # not every team counts hours, and the module adds a panel to every card: the kits that need it turn it on
        ligado_por_padrao=False,
        por_fluxo=True,
        dados_pessoais="horas.servicos.dados_pessoais",
    )
