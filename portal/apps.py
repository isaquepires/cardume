from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_noop

from modulos import Aviso, Modulo, Permissao


class PortalConfig(AppConfig):
    name = "portal"
    verbose_name = _("Portal do cliente")
    modulo = Modulo(
        codigo="portal",
        titulo=_("Portal do cliente"),
        descricao=_(
            "Uma página com a marca da organização onde os contatos acompanham os cards que a equipe publicar para "
            "eles, conversam sobre cada um e fazem pedidos. Eles entram com um link no e-mail, sem senha."
        ),
        # its sign-in page tells anyone that the organization is here, so each one chooses to have it
        ligado_por_padrao=False,
        requer=("contatos", "arquivos"),
        paineis={
            "card": "portal/painel_do_card.html",
            "apagar_card": "portal/ao_apagar_o_card.html",
            "contato": "portal/painel_do_contato.html",
            "configuracoes": "portal/painel_das_configuracoes.html",
        },
        urls="portal.urls",
        urls_gerais="portal.urls_gerais",
        permissoes=(
            Permissao("portal.ver", _("Ver o que está no portal do cliente e as conversas de lá")),
            Permissao("portal.publicar", _("Publicar cards no portal do cliente e escrever para os contatos")),
            Permissao("portal.acessos", _("Dar e tirar o acesso de contatos ao portal do cliente"), membros=False),
        ),
        periodicas=("portal.servicos.rodada",),
        exportar_fluxo="portal.servicos.exportar_fluxo",
        importar_fluxo="portal.servicos.importar_fluxo",
        acoes_de_automacao=("portal.automacao.acao",),
        avisos=(
            Aviso(
                "portal.recado",
                _("Quando um contato escreve no portal do cliente, num card de que participo"),
                gettext_noop("%(remetente)s escreveu no portal do cliente, no card #%(numero)s “%(card)s”."),
            ),
            Aviso(
                "portal.pedido",
                _("Quando chega pelo portal do cliente um pedido que eu lidero"),
                gettext_noop("%(remetente)s fez um pedido pelo portal do cliente: #%(numero)s “%(card)s”."),
            ),
        ),
        dados_pessoais="portal.servicos.dados_pessoais",
    )

    def ready(self):
        from contatos import sinais
        from organizacoes import auditoria

        from . import servicos

        sinais.dados_do_contato.connect(servicos.dados_do_contato, dispatch_uid="portal.dados_do_contato")
        auditoria.registrar_acoes(
            {
                "portal_configurado": (_("Portal do cliente configurado"), _("mudou a configuração do portal do cliente")),
                "portal_acesso_dado": (
                    _("Acesso ao portal do cliente dado"),
                    _("deu acesso ao portal do cliente ao contato número %(contato)s"),
                ),
                "portal_acesso_tirado": (
                    _("Acesso ao portal do cliente tirado"),
                    _("tirou o acesso ao portal do cliente do contato número %(contato)s"),
                ),
            }
        )
