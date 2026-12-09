def organizacao(request):
    """Makes the request's organization and member (set by `com_organizacao`) available to the templates."""
    return {
        "organizacao": getattr(request, "organizacao", None),
        "membro": getattr(request, "membro", None),
    }
