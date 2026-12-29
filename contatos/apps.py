from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import ItemDeMenu, Modulo, Permissao


class ContatosConfig(AppConfig):
    name = "contatos"
    verbose_name = _("Contatos")
    modulo = Modulo(
        codigo="contatos",
        titulo=_("Contatos"),
        descricao=_(
            "Clientes, fornecedores e parceiros, pessoas e empresas, em grupos e ligados aos cards: a página de cada "
            "contato junta o histórico de todos os cards dele, e cada card manda e-mails aos seus contatos."
        ),
        menu=(ItemDeMenu(_("Contatos"), "contatos:lista"),),
        paineis={"card": "contatos/painel_do_card.html", "apagar_card": "contatos/ao_apagar_o_card.html"},
        urls="contatos.urls",
        copiar_card="contatos.servicos.copiar_card",
        permissoes=(
            Permissao("contatos.ver", _("Ver os contatos da organização")),
            Permissao("contatos.gerenciar", _("Criar, alterar e apagar contatos e grupos de contatos")),
            Permissao("contatos.enviar_email", _("Mandar e-mails aos contatos dos cards")),
        ),
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {
                "contato_apagado": (_("Contato apagado"), _("apagou o contato número %(contato)s")),
                "contato_exportado": (_("Dados de contato exportados"), _("exportou os dados do contato número %(contato)s")),
            }
        )
