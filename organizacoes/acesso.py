"""The single place that resolves the request's organization and the role of whoever makes it."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.utils.translation import gettext as _

from modulos.registro import conferir_entrada, ligado

from . import vocabulario
from .models import Membro


def com_organizacao(permissao=None, admin=False, modulo=None, recurso=None):
    """Decorator for views with a `slug` in the URL.

    Requires sign-in, checks that the person is a member of the organization (otherwise 404, so as not to reveal
    that it exists) and passes `organizacao` and `membro` to the view instead of the slug. With `permissao` (a code
    from organizacoes.permissoes or a module's), members whose profile lacks it get a 403; with `admin`, only admins
    get through. With `modulo` (a module's code), the page only exists
    while the module is on in the organization (otherwise 404); with `recurso` (a core feature's code, see
    organizacoes/recursos.py), only while that feature is on. On an organization's own domain, only that
    organization's pages exist. A module may ask for another sign-in first (`Modulo.conferir_entrada`).
    """

    def decorador(view):
        @login_required
        @wraps(view)
        def envolvida(request, slug, *args, **kwargs):
            do_dominio = getattr(request, "organizacao_do_dominio", None)
            if do_dominio is not None and do_dominio.slug != slug:
                raise Http404(_("Organização não encontrada."))
            membro = (
                Membro.objects.select_related("organizacao__plano", "usuario", "perfil")
                .filter(organizacao__slug=slug, usuario=request.user)
                .first()
            )
            if membro is None:
                raise Http404(_("Organização não encontrada."))
            outra_entrada = conferir_entrada(request, membro)
            if outra_entrada is not None:
                return outra_entrada
            if modulo and not ligado(membro.organizacao, modulo):
                raise Http404(_("Este módulo não está ligado na organização."))
            if recurso and not membro.organizacao.recursos[recurso]:
                raise Http404(_("Este recurso está desligado na organização."))
            if admin and not membro.e_admin:
                raise PermissionDenied(_("Só administradores podem fazer isso."))
            if permissao and not membro.pode(permissao):
                raise PermissionDenied(_("Seu perfil de acesso não permite fazer isso."))
            request.organizacao = membro.organizacao
            request.membro = membro
            # the page says the organization's own words for "card" and "flow"
            with vocabulario.ativar(membro.organizacao):
                return view(request, *args, organizacao=membro.organizacao, membro=membro, **kwargs)

        return envolvida

    return decorador
