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
        menu=(
            ItemDeMenu(
                _("Arquivos"),
                "arquivos:lista",
                icone="M4 7a1 1 0 0 1 1-1h4.5l2 2.5H19a1 1 0 0 1 1 1V18a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z",
            ),
        ),
        paineis={"card": "arquivos/painel_do_card.html", "apagar_card": "arquivos/ao_apagar_o_card.html"},
        urls="arquivos.urls",
        respostas_de_formulario="arquivos.respostas.receptor",
        busca="arquivos.servicos.buscar",
        permissoes=(
            Permissao("arquivos.ver", _("Ver os arquivos da organização (os dos cards seguem quem vê o card)")),
            Permissao("arquivos.enviar", _("Enviar arquivos e apagar os que enviou")),
            Permissao("arquivos.gerenciar", _("Apagar arquivos enviados por outras pessoas"), membros=False),
        ),
        dados_pessoais="arquivos.servicos.dados_pessoais",
        imagens_da_capa="arquivos.servicos.imagens_da_capa",
    )
