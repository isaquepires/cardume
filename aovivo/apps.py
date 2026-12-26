from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class AoVivoConfig(AppConfig):
    name = "aovivo"
    verbose_name = _("Atualização ao vivo")
    modulo = Modulo(
        codigo="aovivo",
        titulo=_("Atualização ao vivo"),
        descricao=_(
            "O quadro, a lista, o cronograma e a página do card se atualizam sozinhos quando outra pessoa muda alguma "
            "coisa, sem recarregar a página nem perder o que você está escrevendo."
        ),
        paineis={"cabeca": "aovivo/cabeca.html"},
        urls="aovivo.urls",
    )

    def ready(self):
        from . import mudancas

        mudancas.ligar()
