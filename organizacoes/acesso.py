"""O único ponto que resolve a organização do pedido e o papel de quem pede."""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404

from .models import Membro


def com_organizacao(edicao=False, admin=False):
    """Decorador de views com `slug` na URL.

    Exige login, confere que a pessoa é membro da organização (senão 404, para não revelar que ela existe)
    e passa `organizacao` e `membro` para a view no lugar do slug. Com `edicao`, convidados recebem 403;
    com `admin`, só administradores passam.
    """

    def decorador(view):
        @login_required
        @wraps(view)
        def envolvida(request, slug, *args, **kwargs):
            membro = (
                Membro.objects.select_related("organizacao", "usuario")
                .filter(organizacao__slug=slug, usuario=request.user)
                .first()
            )
            if membro is None:
                raise Http404("Organização não encontrada.")
            if admin and not membro.e_admin:
                raise PermissionDenied("Só administradores podem fazer isso.")
            if edicao and not membro.pode_editar:
                raise PermissionDenied("Convidados não podem editar.")
            request.organizacao = membro.organizacao
            request.membro = membro
            return view(request, *args, organizacao=membro.organizacao, membro=membro, **kwargs)

        return envolvida

    return decorador
