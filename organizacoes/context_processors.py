def organizacao(request):
    """Deixa a organização e o membro do pedido (postos por `com_organizacao`) à vista dos templates."""
    return {
        "organizacao": getattr(request, "organizacao", None),
        "membro": getattr(request, "membro", None),
    }
