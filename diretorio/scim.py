"""The SCIM service itself, under /o/<slug>/diretorio/scim/v2/: what the company's directory calls."""

import json
from functools import wraps

from django.core.cache import cache
from django.core.exceptions import RequestDataTooBig, ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt

from modulos.registro import ligado

from . import esquemas, protocolo, servicos
from .protocolo import ERRO, GRUPO, LISTA, USUARIO, Erro

TIPO_DO_CONTEUDO = "application/scim+json"
# directories work in bursts: a first synchronization sends everyone at once
LIMITE_POR_MINUTO = 1500
POR_PAGINA = 100
# parts of the protocol a service may leave out, and no directory needs
OPCIONAIS = {"Bulk", "Me", ".search", "Users/.search", "Groups/.search"}


def _resposta(dados, status=200, local=""):
    resposta = JsonResponse(
        dados,
        status=status,
        encoder=DjangoJSONEncoder,
        json_dumps_params={"ensure_ascii": False},
        content_type=TIPO_DO_CONTEUDO,
    )
    if local:
        resposta["Location"] = local
    return resposta


def _erro(problema):
    corpo = {"schemas": [ERRO], "status": str(problema.status), "detail": problema.mensagem}
    if problema.tipo:
        corpo["scimType"] = problema.tipo
    resposta = _resposta(corpo, problema.status)
    if problema.status == 401:
        resposta["WWW-Authenticate"] = 'Bearer realm="cardume-scim"'
    if problema.status == 429:
        resposta["Retry-After"] = "60"
    return resposta


def _dentro_do_limite(diretorio):
    contador = f"diretorio:{diretorio.pk}:{timezone.now():%Y%m%d%H%M}"
    cache.add(contador, 0, timeout=120)
    try:
        return cache.incr(contador) <= LIMITE_POR_MINUTO
    except ValueError:
        return True


def _diretorio(request, slug):
    """The directory whose key came in the Authorization header. Only the key counts, never a browser's session."""
    tipo, _espaco, texto = request.headers.get("Authorization", "").partition(" ")
    diretorio = servicos.da_chave(texto.strip()) if tipo.lower() == "bearer" else None
    do_dominio = getattr(request, "organizacao_do_dominio", None)
    if (
        diretorio is None
        or diretorio.organizacao.slug != slug
        or (do_dominio is not None and do_dominio.pk != diretorio.organizacao_id)
    ):
        raise Erro(401, _("Mande a chave do diretório desta organização: Authorization: Bearer <chave>."))
    if not ligado(diretorio.organizacao, "diretorio"):
        raise Erro(403, _("O módulo Diretório da empresa está desligado nesta organização."))
    if not _dentro_do_limite(diretorio):
        raise Erro(429, _("Muitos pedidos em pouco tempo. Tente de novo daqui a um minuto."))
    servicos.marcar_uso(diretorio)
    return diretorio


def do_diretorio(*metodos):
    """Decorator for the service's views: checks the method and the key, passes `diretorio` in place of the slug, and
    turns what goes wrong into SCIM's errors. Without methods, any will do."""

    def decorador(view):
        @csrf_exempt
        @wraps(view)
        def envolvida(request, slug, *args, **kwargs):
            try:
                diretorio = _diretorio(request, slug)
                if metodos and request.method not in metodos:
                    raise Erro(405, _("Este endereço não aceita %(metodo)s.") % {"metodo": request.method})
                resposta = view(request, *args, diretorio=diretorio, **kwargs)
            except Erro as problema:
                resposta = _erro(problema)
            except RequestDataTooBig:
                resposta = _erro(Erro(413, _("O pedido é grande demais.")))
            except ValidationError as problema:
                resposta = _erro(protocolo.invalido(" ".join(problema.messages)))
            if resposta.status_code == 405:
                resposta["Allow"] = ", ".join(metodos)
            add_never_cache_headers(resposta)
            return resposta

        return envolvida

    return decorador


# Reading and writing


def _corpo(request):
    try:
        dados = json.loads(request.body)
    except (ValueError, RecursionError):  # RecursionError: lists within lists, thousands deep
        dados = None
    if not isinstance(dados, dict):
        raise Erro(400, _("O corpo do pedido precisa ser um objeto JSON."), "invalidSyntax")
    return dados


def _inteiro(request, nome, padrao):
    texto = request.GET.get(nome, "")
    try:
        return int(texto) if texto else padrao
    except ValueError:
        raise protocolo.invalido(_("%(nome)s precisa ser um número.") % {"nome": nome}) from None


def _pagina(request, consulta):
    """(items of the page, what the list says about itself). Pages start at 1."""
    inicio = max(_inteiro(request, "startIndex", 1), 1)
    quantos = min(max(_inteiro(request, "count", POR_PAGINA), 0), esquemas.MAXIMO_POR_PAGINA)
    itens = list(consulta[inicio - 1 : inicio - 1 + quantos])
    return itens, {"totalResults": consulta.count(), "startIndex": inicio, "itemsPerPage": len(itens)}


def _filtro(request):
    texto = request.GET.get("filter", "").strip()
    return protocolo.ler_filtro(texto) if texto else []


def _lista(itens, sobre):
    return _resposta({"schemas": [LISTA], **sobre, "Resources": itens})


def _nomes(request, parametro):
    """The attributes in the query, by their first part and in lowercase."""
    nomes = (protocolo.sem_esquema(nome.strip()) for nome in request.GET.get(parametro, "").split(","))
    return {nome.partition(".")[0].lower() for nome in nomes if nome}


def _escolher(request, dados):
    """Only the attributes the query wants."""
    so, menos = _nomes(request, "attributes"), _nomes(request, "excludedAttributes")
    sempre = {"schemas", "id"}
    return {
        nome: valor
        for nome, valor in dados.items()
        if nome in sempre or ((not so or nome.lower() in so) and nome.lower() not in menos)
    }


def _endereco(request, diretorio, nome, *args):
    return request.build_absolute_uri(reverse(f"diretorio:{nome}", args=[diretorio.organizacao.slug, *args]))


# People


def _pessoa(request, diretorio, usuario, pessoa, membro):
    criada = pessoa.criada_em or (membro.entrou_em if membro else usuario.date_joined)
    dados = {
        "schemas": [USUARIO],
        "id": str(usuario.pk),
        **pessoa.dados,
        "active": membro is not None,
        "meta": {
            "resourceType": "User",
            "created": criada,
            "lastModified": pessoa.alterada_em or criada,
            "location": _endereco(request, diretorio, "pessoa", usuario.pk),
        },
    }
    return _escolher(request, dados)


def _uma_pessoa(request, diretorio, pk, status=200):
    [descrita] = servicos.descrever(diretorio, [servicos.usuario_do_id(diretorio, str(pk))])
    local = _endereco(request, diretorio, "pessoa", pk) if status == 201 else ""
    return _resposta(_pessoa(request, diretorio, *descrita), status, local)


@do_diretorio("GET", "POST")
def pessoas(request, diretorio):
    if request.method == "POST":
        usuario = servicos.criar_pessoa(diretorio, protocolo.ler_pessoa(_corpo(request)))
        return _uma_pessoa(request, diretorio, usuario.pk, status=201)
    contas, sobre = _pagina(request, servicos.filtrar_usuarios(diretorio, _filtro(request)))
    return _lista([_pessoa(request, diretorio, *descrita) for descrita in servicos.descrever(diretorio, contas)], sobre)


@do_diretorio("GET", "PUT", "PATCH", "DELETE")
def pessoa(request, diretorio, pk):
    usuario = servicos.usuario_do_id(diretorio, pk)
    if request.method == "DELETE":
        servicos.apagar_pessoa(diretorio, usuario)
        return HttpResponse(status=204)
    if request.method == "PUT":
        servicos.mudar_pessoa(diretorio, usuario, dados=protocolo.ler_pessoa(_corpo(request)))
    elif request.method == "PATCH":
        servicos.mudar_pessoa(diretorio, usuario, operacoes=protocolo.ler_operacoes(_corpo(request)))
    return _uma_pessoa(request, diretorio, usuario.pk)


# Groups


def _grupo(request, diretorio, grupo):
    dados = {
        "schemas": [GRUPO],
        "id": str(grupo.pk),
        "displayName": grupo.nome,
        "meta": {
            "resourceType": "Group",
            "created": grupo.criado_em,
            "lastModified": grupo.alterado_em,
            "location": _endereco(request, diretorio, "grupo", grupo.pk),
        },
    }
    if grupo.id_externo:
        dados["externalId"] = grupo.id_externo
    dados = _escolher(request, dados | {"members": []})
    if "members" in dados:
        # looked up only when wanted: a group may have thousands, and directories usually leave them out
        dados["members"] = [
            {
                "value": str(membro.usuario_id),
                "display": membro.usuario.nome_de_exibicao,
                "type": "User",
                "$ref": _endereco(request, diretorio, "pessoa", membro.usuario_id),
            }
            for membro in grupo.pessoas.select_related("usuario").order_by("usuario")
        ]
    return dados


@do_diretorio("GET", "POST")
def grupos(request, diretorio):
    if request.method == "POST":
        grupo = servicos.criar_grupo(diretorio, protocolo.ler_grupo(_corpo(request)))
        return _resposta(
            _grupo(request, diretorio, grupo), 201, _endereco(request, diretorio, "grupo", grupo.pk)
        )
    itens, sobre = _pagina(request, servicos.filtrar_grupos(diretorio, _filtro(request)))
    return _lista([_grupo(request, diretorio, item) for item in itens], sobre)


@do_diretorio("GET", "PUT", "PATCH", "DELETE")
def grupo(request, diretorio, pk):
    alvo = servicos.grupo_do_id(diretorio, pk)
    if request.method == "DELETE":
        servicos.apagar_grupo(alvo)
        return HttpResponse(status=204)
    if request.method == "PATCH":
        servicos.mudar_grupo(alvo, operacoes=protocolo.ler_operacoes(_corpo(request)))
        # the directory knows what it changed, and the group may be large
        return HttpResponse(status=204)
    if request.method == "PUT":
        servicos.mudar_grupo(alvo, dados=protocolo.ler_grupo(_corpo(request)))
    return _resposta(_grupo(request, diretorio, alvo))


# What the service does


def _com_local(dados, tipo, local):
    return dados | {"meta": {"resourceType": tipo, "location": local}}


@do_diretorio("GET")
def configuracao(request, diretorio):
    local = _endereco(request, diretorio, "configuracao")
    return _resposta(_com_local(esquemas.configuracao(), "ServiceProviderConfig", local))


def _descricao(request, diretorio, nome, tipo, ler, conhecidos, um):
    """A list of descriptions, or one of them."""

    def ver(qual):
        return _com_local(ler(qual), tipo, _endereco(request, diretorio, nome, qual))

    if um:
        if um not in conhecidos:
            raise Erro(404, _("Não encontrado."))
        return _resposta(ver(um))
    if "filter" in request.GET:
        raise Erro(403, _("Esta lista não aceita filtro."))  # RFC 7644, section 4
    itens = [ver(qual) for qual in conhecidos]
    return _lista(itens, {"totalResults": len(itens), "startIndex": 1, "itemsPerPage": len(itens)})


@do_diretorio("GET")
def tipos(request, diretorio, um=""):
    return _descricao(request, diretorio, "tipo", "ResourceType", esquemas.tipo, esquemas.TIPOS, um)


@do_diretorio("GET")
def descricoes(request, diretorio, um=""):
    return _descricao(request, diretorio, "esquema", "Schema", esquemas.esquema, esquemas.ESQUEMAS, um)


@do_diretorio()
def desconhecido(request, diretorio, resto=""):
    if resto.strip("/") in OPCIONAIS:
        raise Erro(501, _("O serviço SCIM do Cardume não tem este recurso, que é opcional."))
    raise Erro(404, _("Este endereço não existe no serviço SCIM do Cardume."))
