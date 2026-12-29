from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class CronogramaConfig(AppConfig):
    name = "cronograma"
    verbose_name = _("Cronograma")
    modulo = Modulo(
        codigo="cronograma",
        titulo=_("Cronograma"),
        descricao=_(
            "Cada fluxo visto como um gráfico de Gantt: cada card é uma barra do início ao prazo, agrupada pela "
            "coluna em que está, com o dia de hoje marcado. O início e o prazo mudam ali mesmo."
        ),
        urls="cronograma.urls",
        paineis={"visoes": "cronograma/visao.html"},
        por_fluxo=True,
        copiar_card="cronograma.servicos.copiar_card",
    )
