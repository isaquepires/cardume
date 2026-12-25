"""How an API request is checked and answered: the key in the Authorization header, the organization in the URL,
the person's access, and the JSON of every answer, errors included."""

import json
from functools import wraps

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.paginator import EmptyPage, Paginator
from django.core.serializers.json import DjangoJSONEncoder
from django.http import Http404, JsonResponse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt

from modulos.registro import ligado
from organizacoes import vocabulario
from organizacoes.models import Membro

from . import servicos

METODOS_DE_ESCRITA = {"POST", "PATCH", "PUT", "DELETE"}
LIMITE_POR_MINUTO = 120
POR_PAGINA = 50
MAXIMO_POR_PAGINA = 100


class Erro(Exception):
    """Raised inside an API view to answer with an error. `codigo` is stable, for programs; `mensagem`, for people."""

    def __init__(self, status, codigo, mensagem, campos=None):
        super().__init__(mensagem)
        self.status = status
        self.codigo = codigo
        self.mensagem = str(mensagem)
        self.campos = campos


def resposta(dados, status=200):
    return JsonResponse(dados, status=status, encoder=DjangoJSONEncoder, json_dumps_params={"ensure_ascii": False})


def erro(status, codigo, mensagem, campos=None):
    corpo = {"erro": {"codigo": codigo, "mensagem": str(mensagem)}}
    if campos:
        corpo["erro"]["campos"] = campos
    resposta_de_erro = resposta(corpo, status=status)
    if status == 401:
        resposta_de_erro["WWW-Authenticate"] = 'Bearer realm="cardume"'
    return resposta_de_erro


def corpo(request):
    """The request's JSON body, as a dict."""
    if not request.body:
        return {}
    try:
        dados = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        raise Erro(400, "json_invalido", _("O corpo do pedido não é um JSON válido.")) from None
    if not isinstance(dados, dict):
        raise Erro(400, "json_invalido", _("O corpo do pedido precisa ser um objeto JSON."))
    return dados


def campos_aceitos(dados, aceitos):
    desconhecidos = sorted(set(dados) - set(aceitos))
    if desconhecidos:
        raise Erro(
            400,
            "campos_desconhecidos",
            _("Campos que não se aceitam aqui: %(campos)s. Aceitos: %(aceitos)s.")
            % {"campos": ", ".join(desconhecidos), "aceitos": ", ".join(aceitos)},
        )


def erros_do_formulario(form):
    """The form's errors, as {field: [messages]}, to answer with a 400."""
    return {campo: [str(mensagem) for mensagem in mensagens] for campo, mensagens in form.errors.items()}


def numero(texto, nome):
    """A whole number from the query string, or None when absent."""
    if texto in (None, ""):
        return None
    try:
        return int(texto)
    except (TypeError, ValueError):
        raise Erro(400, "parametro_invalido", _("%(nome)s precisa ser um número.") % {"nome": nome}) from None


def paginar(request, consulta, converter):
    """A page of the query, converted to JSON, with links to the pages around it."""
    por_pagina = min(numero(request.GET.get("por_pagina"), "por_pagina") or POR_PAGINA, MAXIMO_POR_PAGINA)
    paginador = Paginator(consulta, max(por_pagina, 1))
    try:
        pagina = paginador.page(numero(request.GET.get("pagina"), "pagina") or 1)
    except EmptyPage:
        raise Erro(404, "pagina_inexistente", _("Esta página não existe.")) from None

    def link(numero_da_pagina):
        parametros = request.GET.copy()
        parametros["pagina"] = numero_da_pagina
        return request.build_absolute_uri(f"{request.path}?{parametros.urlencode()}")

    return {
        "resultados": [converter(item) for item in pagina.object_list],
        "total": paginador.count,
        "pagina": pagina.number,
        "paginas": paginador.num_pages,
        "proxima": link(pagina.next_page_number()) if pagina.has_next() else None,
        "anterior": link(pagina.previous_page_number()) if pagina.has_previous() else None,
    }


def _dentro_do_limite(chave):
    """Whether the key may make another request this minute; counts it if so."""
    contador = f"api:{chave.pk}:{timezone.now():%Y%m%d%H%M}"
    cache.add(contador, 0, timeout=120)
    try:
        return cache.incr(contador) <= LIMITE_POR_MINUTO
    except ValueError:
        return True


def exigir(membro, permissao):
    if not membro.pode(permissao):
        raise Erro(403, "sem_permissao", _("Seu perfil de acesso não permite fazer isso."))


def com_chave(metodos=("GET",)):
    """Decorator for API views with a `slug` in the URL.

    Takes the key from "Authorization: Bearer <key>": only a key, never the browser's session, so a page on another
    site cannot use someone's sign-in to call the API. The key must be active and of this organization, and its
    person still a member allowed to use the API; then the view gets `organizacao`, `membro` and `chave`. A read-only
    key gets a 403 on writes. Inside the view, raise Erro to answer with an error; Http404 and ValidationError become
    one too, so every answer is JSON.
    """

    def decorador(view):
        @csrf_exempt
        @wraps(view)
        def envolvida(request, slug, *args, **kwargs):
            if request.method not in metodos:
                resposta_405 = erro(405, "metodo_nao_permitido", _("Este endereço não aceita %(metodo)s.") % {
                    "metodo": request.method
                })
                resposta_405["Allow"] = ", ".join(metodos)
                return resposta_405
            tipo, _espaco, texto = request.headers.get("Authorization", "").partition(" ")
            if tipo.lower() != "bearer" or not texto.strip():
                return erro(401, "chave_ausente", _('Mande a chave de API no cabeçalho "Authorization: Bearer <chave>".'))
            chave = servicos.chave_ativa(texto.strip())
            do_dominio = getattr(request, "organizacao_do_dominio", None)
            if (
                chave is None
                or chave.organizacao.slug != slug
                or (do_dominio is not None and do_dominio.pk != chave.organizacao_id)
                or not chave.usuario.is_active
            ):
                return erro(401, "chave_invalida", _("A chave é inválida, expirou, foi revogada ou é de outra organização."))
            organizacao = chave.organizacao
            membro = (
                Membro.objects.select_related("organizacao__plano", "usuario", "perfil")
                .filter(organizacao=organizacao, usuario=chave.usuario)
                .first()
            )
            if membro is None:
                return erro(401, "chave_invalida", _("A chave é inválida, expirou, foi revogada ou é de outra organização."))
            if not ligado(organizacao, "api"):
                return erro(404, "modulo_desligado", _("A API não está ligada nesta organização."))
            if not _dentro_do_limite(chave):
                resposta_429 = erro(
                    429, "limite_excedido", _("Muitos pedidos com esta chave. Tente de novo daqui a um minuto.")
                )
                resposta_429["Retry-After"] = "60"
                return resposta_429
            if not membro.pode("api.usar"):
                return erro(403, "sem_permissao", _("Seu perfil de acesso não permite usar a API."))
            if request.method in METODOS_DE_ESCRITA and chave.somente_leitura:
                return erro(403, "somente_leitura", _("Esta chave é somente leitura."))
            servicos.marcar_uso(chave)
            request.user = chave.usuario
            request.organizacao = organizacao
            request.membro = membro
            # the messages say the organization's own words for "card" and "flow"
            with vocabulario.ativar(organizacao):
                try:
                    return view(request, *args, organizacao=organizacao, membro=membro, chave=chave, **kwargs)
                except Erro as problema:
                    return erro(problema.status, problema.codigo, problema.mensagem, problema.campos)
                except Http404:
                    return erro(404, "nao_encontrado", _("Não encontrado, ou você não tem acesso."))
                except ValidationError as problema:
                    return erro(400, "dados_invalidos", " ".join(problema.messages))

        return envolvida

    return decorador
