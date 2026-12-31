"""The icons of the menus and buttons: lines drawn in a 24 by 24 box, in the color of the text around them.

They are Cardume's own and live here, in the page itself, so nothing else has to be downloaded. A module gives the
drawing of its menu item itself (`ItemDeMenu.icone`); these are the core's."""

ICONES = {
    "painel": "M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5h-5v5H5a1 1 0 0 1-1-1z",
    "fluxos": "M4 5h4v14H4zM10 5h4v9h-4zM16 5h4v11h-4z",
    "cards": "M4 9h12v10H4zM8 9V5h12v10h-4",
    "tarefas": "M19 12.5V18a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h8.5M9 11l3 3 8-8",
    "pessoas": (
        "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3.5 19c.4-3 2.5-4.7 5.5-4.7s5.1 1.7 5.5 4.7"
        "M15.5 5.3a3 3 0 0 1 0 5.4M17 14.6c2 .5 3.2 2 3.5 4.4"
    ),
    "configuracoes": (
        "M4 7h8.8M17.2 7H20M4 17h2.8M11.2 17H20"
        "M15 9.2a2.2 2.2 0 1 0 0-4.4 2.2 2.2 0 0 0 0 4.4zM9 19.2a2.2 2.2 0 1 0 0-4.4 2.2 2.2 0 0 0 0 4.4z"
    ),
    "modulo": "M5 5h6v6H5zM13 5h6v6h-6zM5 13h6v6H5zM13 13h6v6h-6z",
    "menu": "M4 7h16M4 12h16M4 17h16",
    "lista-de-fluxos": "M4 5h16v14H4zM10 5v14",
    "estrela": "m12 4 2.4 5 5.6.7-4.1 3.8 1.1 5.5-5-2.7L7 19l1.1-5.5L4 9.7 9.6 9z",
    "cadeado": "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3",
    "mais": "M12 5v14M5 12h14",
    "filtro": "M4 7h16M7 12h10M10 17h4",
    "fechar": "M7 7l10 10M17 7 7 17",
}
