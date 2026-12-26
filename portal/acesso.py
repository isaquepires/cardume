"""The portal's own sign-in: the browser's session keeps which access it opened in each organization, apart from the
members' accounts. One is never the other: a member does not come into the portal for being signed in, and a contact
in the portal is nobody to the rest of Cardume."""

from functools import wraps

from django.http import Http404
from django.shortcuts import redirect
from django.utils import translation
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache

from modulos.registro import ligado
from organizacoes.models import Organizacao

from .models import Acesso

NA_SESSAO = "portal"


def do_portal(view):
    """For the pages anyone may open: finds the organization by the slug, if it has the portal on. On an
    organization's own domain, only its portal exists."""

    @never_cache
    @wraps(view)
    def envolvida(request, slug, *args, **kwargs):
        organizacao = Organizacao.objects.select_related("plano").filter(slug=slug).first()
        do_dominio = request.organizacao_do_dominio
        if organizacao is None or not ligado(organizacao, "portal") or (do_dominio is not None and do_dominio != organizacao):
            raise Http404
        return view(request, organizacao, *args, **kwargs)

    return envolvida


def do_contato(view):
    """For the pages of whoever is in: the view gets the `Acesso`; the others go to the sign-in page."""

    @do_portal
    @wraps(view)
    def envolvida(request, organizacao, *args, **kwargs):
        acesso = quem_entrou(request, organizacao)
        if acesso is None:
            destino = redirect("portal-geral:entrar", slug=organizacao.slug)
            if "numero" in kwargs:  # from an email's link: the way back once they are in
                destino["Location"] += f"?assunto={kwargs['numero']}"
            return destino
        idioma = translation.get_language() or ""
        if acesso.idioma != idioma:  # what the portal sends them goes in the language they read it in
            acesso.idioma = idioma
            acesso.save(update_fields=["idioma"])
        return view(request, acesso, *args, **kwargs)

    return envolvida


def quem_entrou(request, organizacao):
    guardado = request.session.get(NA_SESSAO, {}).get(str(organizacao.pk))
    if not guardado:
        return None
    pk, chave = guardado
    acesso = (
        Acesso.objects.validos()
        .filter(organizacao=organizacao, pk=pk)
        .select_related("organizacao__plano", "contato__empresa")
        .first()
    )
    return acesso if acesso is not None and constant_time_compare(acesso.chave, chave) else None


def guardar(request, acesso):
    # a session someone else may know the key of does not become the contact's
    request.session.cycle_key()
    request.session[NA_SESSAO] = {**request.session.get(NA_SESSAO, {}), str(acesso.organizacao_id): [acesso.pk, acesso.chave]}


def esquecer(request, organizacao):
    guardados = dict(request.session.get(NA_SESSAO, {}))
    if guardados.pop(str(organizacao.pk), None) is not None:
        request.session[NA_SESSAO] = guardados
