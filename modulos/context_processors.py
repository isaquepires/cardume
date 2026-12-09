from django.urls import reverse

from .registro import ligados


def modulos(request):
    """The menu items of the modules turned on in the request's organization."""
    organizacao = getattr(request, "organizacao", None)
    if organizacao is None:
        return {"menu_dos_modulos": []}
    itens = []
    for modulo in ligados(organizacao):
        for item in modulo.menu:
            url = reverse(item.url, args=[organizacao.slug])
            itens.append({"titulo": item.titulo, "url": url, "atual": request.path.startswith(url)})
    return {"menu_dos_modulos": itens}
