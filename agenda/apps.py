from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_noop

from modulos import Aviso, ItemDeMenu, Modulo, Permissao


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
        menu=(
            ItemDeMenu(
                _("Agenda"),
                "agenda:mes",
                icone="M5 6h14v13H5zM5 10h14M9 4v3M15 4v3",
            ),
        ),
        paineis={"card": "agenda/painel_do_card.html", "painel_colunas": "agenda/painel_do_painel.html"},
        urls="agenda.urls",
        busca="agenda.servicos.buscar",
        permissoes=(
            Permissao("agenda.ver", _("Ver a agenda da organização")),
            Permissao("agenda.criar", _("Marcar compromissos e mudar os que marcou")),
            Permissao("agenda.gerenciar", _("Mudar e apagar compromissos marcados por outras pessoas"), membros=False),
        ),
        avisos=(
            Aviso(
                "agenda.participante",
                _("Quando alguém me inclui num compromisso"),
                gettext_noop("%(autor)s incluiu você no compromisso “%(titulo)s” (%(quando)s)."),
                valores="agenda.servicos.valores_do_aviso",
            ),
        ),
        dados_pessoais="agenda.servicos.dados_pessoais",
    )

    def ready(self):
        from contas.sinais import conta_retomada
        from trabalho import sinais

        from . import servicos

        sinais.card_sera_apagado.connect(servicos.card_sera_apagado, dispatch_uid="agenda.card_sera_apagado")
        conta_retomada.connect(servicos.apagar_assinaturas_da_conta_retomada, dispatch_uid="agenda_conta_retomada")
