"""Remembers each person's language, for what Cardume sends them when they are not on the site."""

from django.contrib.auth import get_user_model


class LembrarIdioma:
    """After the page is drawn, stores the language it was drawn in on the person's account, when it changed."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        resposta = self.get_response(request)
        usuario = getattr(request, "user", None)
        idioma = getattr(request, "LANGUAGE_CODE", "")
        if usuario is not None and usuario.is_authenticated and idioma and usuario.idioma != idioma:
            usuario.idioma = idioma
            get_user_model().objects.filter(pk=usuario.pk).update(idioma=idioma)
        return resposta
