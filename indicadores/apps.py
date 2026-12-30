from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import ItemDeMenu, Modulo, Permissao


class IndicadoresConfig(AppConfig):
    name = "indicadores"
    verbose_name = _("Indicadores")
    modulo = Modulo(
        codigo="indicadores",
        titulo=_("Indicadores"),
        descricao=_(
            "Painéis com os números que importam para a equipe: quantos cards há com certos filtros, os cards por "
            "coluna, líder, tag, status ou fluxo, os terminados por semana, o lead time e listas de cards. Cada "
            "pessoa vê os números dos cards que pode ver."
        ),
        menu=(
            ItemDeMenu(
                _("Indicadores"),
                "indicadores:inicio",
                icone="M4 20h16M7 16v-4M12 16V6M17 16v-7",
            ),
        ),
        urls="indicadores.urls",
        # the throughput and lead time come from the reports' metrics
        requer=("relatorios",),
        permissoes=(
            Permissao("indicadores.ver", _("Ver os painéis de indicadores da organização e montar painéis só seus")),
            Permissao(
                "indicadores.gerenciar", _("Criar, alterar e apagar os painéis de indicadores da organização"),
                membros=False,
            ),
        ),
        dados_pessoais="indicadores.servicos.dados_pessoais",
    )

    def ready(self):
        from organizacoes import auditoria

        auditoria.registrar_acoes(
            {
                "painel_criado": (_("Painel de indicadores criado"), _("criou o painel de indicadores %(painel)s")),
                "painel_alterado": (_("Painel de indicadores alterado"), _("alterou o painel de indicadores %(painel)s")),
                "painel_apagado": (_("Painel de indicadores apagado"), _("apagou o painel de indicadores %(painel)s")),
            }
        )
