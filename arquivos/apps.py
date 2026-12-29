from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import ItemDeMenu, Modulo, Permissao


class ArquivosConfig(AppConfig):
    name = "arquivos"
    verbose_name = _("Arquivos")
    modulo = Modulo(
        codigo="arquivos",
        titulo=_("Arquivos"),
        descricao=_(
            "Arquivos nos cards e da organização, guardados no próprio banco do Cardume, com um limite por arquivo e "
            "uma cota de espaço por organização."
        ),
        menu=(ItemDeMenu(_("Arquivos"), "arquivos:lista"),),
        paineis={"card": "arquivos/painel_do_card.html", "apagar_card": "arquivos/ao_apagar_o_card.html"},
        urls="arquivos.urls",
        permissoes=(
            Permissao("arquivos.ver", _("Ver os arquivos da organização (os dos cards seguem quem vê o card)")),
            Permissao("arquivos.enviar", _("Enviar arquivos e apagar os que enviou")),
            Permissao("arquivos.gerenciar", _("Apagar arquivos enviados por outras pessoas"), membros=False),
        ),
        dados_pessoais="arquivos.servicos.dados_pessoais",
    )
