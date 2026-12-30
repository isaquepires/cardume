from .menu import COOKIE, grupos_de_fluxos


def menu(request):
    """The side menu: its flows, looked up only by the pages that show it, and whether the person closed their list."""
    membro = getattr(request, "membro", None)
    return {
        "menu_de_fluxos": lambda: grupos_de_fluxos(membro) if membro else [],
        "menu_recolhido": request.COOKIES.get(COOKIE) == "recolhido",
    }
