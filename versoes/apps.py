from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class VersoesConfig(AppConfig):
    name = "versoes"
    verbose_name = _("Versões da descrição")
    modulo = Modulo(
        codigo="versoes",
        titulo=_("Versões da descrição"),
        descricao=_(
            "Cada mudança na descrição de um card fica guardada: dá para ver o que mudou, quem mudou e quando, e "
            "voltar a uma versão anterior."
        ),
        paineis={"card": "versoes/painel_do_card.html"},
        urls="versoes.urls",
        dados_pessoais="versoes.servicos.dados_pessoais",
    )

    def ready(self):
        from trabalho import sinais

        from . import servicos

        sinais.card_editado.connect(servicos.card_editado, dispatch_uid="versoes.card_editado")
