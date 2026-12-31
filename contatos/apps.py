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
        menu=(
            ItemDeMenu(
                _("Contatos"),
                "contatos:lista",
                icone="M12 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM5 20c.6-3.6 3.3-5.5 7-5.5s6.4 1.9 7 5.5",
            ),
        ),
        paineis={"card": "contatos/painel_do_card.html", "apagar_card": "contatos/ao_apagar_o_card.html"},
        urls="contatos.urls",
        respostas_de_formulario="contatos.respostas.receptor",
        busca="contatos.busca.buscar",
        copiar_card="contatos.servicos.copiar_card",
        detalhes_da_capa="contatos.servicos.detalhes_da_capa",
        acoes_de_automacao=("contatos.automacao.enviar_email", "contatos.automacao.ligar"),
        importador="contatos.importacao.importador",
        destinos_de_importacao="contatos.importacao.destinos",
        permissoes=(
            Permissao("contatos.ver", _("Ver os contatos da organização")),
            Permissao("contatos.gerenciar", _("Criar, alterar e apagar contatos e grupos de contatos")),
            Permissao("contatos.enviar_email", _("Mandar e-mails aos contatos dos cards")),
            Permissao("contatos.configurar", _("Criar, mudar e apagar os campos próprios dos contatos"), membros=False),
        ),
        dados_pessoais="contatos.campos.dados_pessoais",
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {
                "contato_apagado": (_("Contato apagado"), _("apagou o contato número %(contato)s")),
                "contato_exportado": (_("Dados de contato exportados"), _("exportou os dados do contato número %(contato)s")),
                "contatos_importados": (_("Contatos importados"), _("importou %(n)s contatos do arquivo %(arquivo)s")),
                "importacao_contatos_desfeita": (
                    _("Importação de contatos desfeita"),
                    _("desfez a importação do arquivo %(arquivo)s e apagou %(n)s contatos"),
                ),
                "campo_de_contato_criado": (_("Campo dos contatos criado"), _("criou o campo %(campo)s dos contatos")),
                "campo_de_contato_alterado": (_("Campo dos contatos alterado"), _("mudou o campo %(campo)s dos contatos")),
                "campo_de_contato_apagado": (_("Campo dos contatos apagado"), _("apagou o campo %(campo)s dos contatos")),
            }
        )
