from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import ItemDeMenu, Modulo, Permissao


class AgendaConfig(AppConfig):
    name = "agenda"
    verbose_name = _("Agenda")
    modulo = Modulo(
        codigo="agenda",
        titulo=_("Agenda"),
        descricao=_(
            "Compromissos com dia e hora, de um card ou da equipe, que podem ser privados; um calendário do mês com "
            "os prazos de cards e tarefas, e um link para acompanhar tudo no Google Agenda, no Outlook ou no celular."
        ),
        menu=(ItemDeMenu(_("Agenda"), "agenda:mes"),),
        paineis={"card": "agenda/painel_do_card.html", "painel_colunas": "agenda/painel_do_painel.html"},
        urls="agenda.urls",
        permissoes=(
            Permissao("agenda.ver", _("Ver a agenda da organização")),
            Permissao("agenda.criar", _("Marcar compromissos e mudar os que marcou")),
            Permissao("agenda.gerenciar", _("Mudar e apagar compromissos marcados por outras pessoas"), membros=False),
        ),
        dados_pessoais="agenda.servicos.dados_pessoais",
    )
