"""A module that exists only in the tests, with a page, a menu item, a panel on the card page and a permission."""

from django.apps import AppConfig

from modulos import ItemDeMenu, Modulo, Permissao


class ExemploConfig(AppConfig):
    name = "modulos.tests.exemplo"
    label = "modulo_de_exemplo"
    modulo = Modulo(
        codigo="exemplo",
        titulo="Exemplo",
        descricao="Um módulo que só existe nos testes.",
        menu=(ItemDeMenu("Exemplo", "exemplo:inicio"),),
        paineis={"card": "exemplo/painel_do_card.html"},
        urls="modulos.tests.exemplo.urls",
        permissoes=(Permissao("exemplo.ver", "Ver a página do exemplo"),),
        ligado_por_padrao=False,
    )
