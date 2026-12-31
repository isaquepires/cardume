from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo, Permissao


class ImportacaoConfig(AppConfig):
    name = "importacao"
    verbose_name = _("Importação")
    modulo = Modulo(
        codigo="importacao",
        titulo=_("Importação"),
        descricao=_(
            "Trazer cards de uma planilha (Excel ou CSV) ou de um quadro do Trello, para um fluxo novo ou um que já "
            "existe, e contatos de uma planilha, com uma conferência antes de criar e a opção de desfazer depois."
        ),
        paineis={
            "configuracoes": "importacao/painel_das_configuracoes.html",
            "configurar_fluxo": "importacao/painel_do_fluxo.html",
            "novo_fluxo": "importacao/painel_do_novo_fluxo.html",
            "contatos": "importacao/botao_dos_contatos.html",
        },
        urls="importacao.urls",
        permissoes=(
            # hundreds of cards at once, and tags with them: a choice of whoever runs the organization
            Permissao("importacao.importar", _("Importar cards e contatos de planilhas e do Trello"), membros=False),
        ),
        periodicas=("importacao.servicos.limpar_rascunhos",),
        dados_pessoais="importacao.servicos.dados_pessoais",
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {
                "importacao_feita": (_("Cards importados"), _("importou %(arquivo)s para %(fluxo)s: %(cards)s cards")),
                "importacao_desfeita": (
                    _("Importação desfeita"),
                    _("desfez a importação de %(arquivo)s: %(cards)s cards apagados"),
                ),
            }
        )
