from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_noop

from modulos import Aviso, ItemDeMenu, Modulo, Permissao


class AtendimentoConfig(AppConfig):
    name = "atendimento"
    verbose_name = _("Caixa de atendimento")
    modulo = Modulo(
        codigo="atendimento",
        titulo=_("Caixa de atendimento"),
        descricao=_(
            "Um endereço de e-mail da organização: cada conversa nova vira um card numa coluna escolhida, com o "
            "remetente como contato, e as respostas voltam para o card certo."
        ),
        requer=("contatos",),
        menu=(
            ItemDeMenu(
                _("Atendimento"),
                "atendimento:caixa",
                icone="M5 5h14a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-7l-4.5 3.5V16H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z",
            ),
        ),
        urls="atendimento.urls",
        permissoes=(
            Permissao("atendimento.ver", _("Ver a caixa de atendimento")),
            Permissao("atendimento.configurar", _("Escolher onde os e-mails da caixa viram cards"), membros=False),
        ),
        periodicas=("atendimento.servicos.buscar_emails",),
        exportar_fluxo="atendimento.servicos.exportar_fluxo",
        importar_fluxo="atendimento.servicos.importar_fluxo",
        avisos=(
            Aviso(
                "atendimento.email",
                _("Quando chega um e-mail num card de que participo"),
                gettext_noop("Chegou um e-mail de %(remetente)s no card #%(numero)s “%(card)s”: “%(assunto)s”."),
            ),
        ),
    )

    def ready(self):
        from contatos import sinais
        from organizacoes import auditoria

        from . import servicos

        sinais.endereco_de_resposta.connect(servicos.endereco_de_resposta, dispatch_uid="atendimento.resposta")
        auditoria.registrar_acoes(
            {"caixa_configurada": (_("Caixa de atendimento configurada"), _("configurou a caixa de atendimento"))}
        )
