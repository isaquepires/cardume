from dataclasses import replace

from django.contrib import messages
from django.contrib.auth import login
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django_htmx.http import HttpResponseClientRedirect

from modulos.registro import ligado
from organizacoes.acesso import com_organizacao
from organizacoes.dominios import endereco
from organizacoes.marca import marca_da
from organizacoes.models import Organizacao

from . import dominios, oidc, servicos
from .forms import ContaForm, DominioForm, OpcoesForm
from .identidade import EntradaRecusada
from .models import ContaDaEmpresa, Dominio

DOCUMENTACAO = "https://github.com/isaquepires/cardume/blob/main/docs/SSO.md"
BACKEND = "django.contrib.auth.backends.ModelBackend"


# Settings, for admins


def _conta(organizacao):
    return ContaDaEmpresa.objects.filter(organizacao=organizacao).select_related("organizacao", "perfil").first()


def _pagina(request, organizacao, **contexto):
    conta = _conta(organizacao)
    tipo = contexto.pop("tipo", None) or request.GET.get("tipo") or (conta.tipo if conta else "")
    if tipo not in ContaDaEmpresa.Tipo.values:
        tipo = ""
    if tipo and "form_conta" not in contexto:
        contexto["form_conta"] = ContaForm(instance=conta, organizacao=organizacao, tipo=tipo)
    if conta and "form_opcoes" not in contexto:
        contexto["form_opcoes"] = OpcoesForm(instance=conta)
    volta = reverse("sso:retorno", args=[organizacao.slug])
    # one address for each host people may use: the installation's and the organization's own
    voltas = list(dict.fromkeys([request.build_absolute_uri(volta), endereco(organizacao, volta)]))
    return render(
        request,
        "sso/configurar.html",
        {
            "conta": conta,
            "tipo": tipo,
            "nome_do_tipo": ContaDaEmpresa.Tipo(tipo).label if tipo else "",
            "tipos": ContaDaEmpresa.Tipo.choices,
            "trocando": bool(conta and tipo != conta.tipo),
            "dominios": organizacao.dominios_de_email.all(),
            "form_dominio": DominioForm(),
            "voltas": voltas,
            "pagina_de_entrada": request.build_absolute_uri(reverse("sso:entrar", args=[organizacao.slug])),
            "documentacao": DOCUMENTACAO,
            **contexto,
        },
    )


@require_GET
@com_organizacao(modulo="sso", admin=True)
def configurar(request, organizacao, membro):
    return _pagina(request, organizacao)


@require_POST
@com_organizacao(modulo="sso", admin=True)
def salvar_conta(request, organizacao, membro):
    tipo = request.POST.get("tipo", "")
    if tipo not in ContaDaEmpresa.Tipo.values:
        raise Http404
    # changed on the form's own copy, so a refused form leaves the page showing what is saved
    form = ContaForm(request.POST, instance=_conta(organizacao), organizacao=organizacao, tipo=tipo)
    if not form.is_valid():
        return _pagina(request, organizacao, tipo=tipo, form_conta=form)
    conta = servicos.salvar_conta(form, request.user)
    if conta.testada_em:
        messages.success(request, _("Configuração salva."))
    else:
        messages.success(request, _("Configuração salva. Agora teste a entrada."))
    return redirect("sso:configurar", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="sso", admin=True)
def salvar_opcoes(request, organizacao, membro):
    conta = get_object_or_404(ContaDaEmpresa.objects.select_related("organizacao"), organizacao=organizacao)
    form = OpcoesForm(request.POST, instance=conta)
    if not form.is_valid():
        return _pagina(request, organizacao, form_opcoes=form)
    servicos.salvar_opcoes(form, request.user)
    messages.success(request, _("Opções salvas."))
    return redirect("sso:configurar", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="sso", admin=True)
def apagar_conta(request, organizacao, membro):
    servicos.apagar_conta(get_object_or_404(ContaDaEmpresa, organizacao=organizacao), request.user)
    messages.success(request, _("Configuração apagada. As pessoas voltam a entrar com e-mail e senha."))
    return redirect("sso:configurar", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="sso", admin=True)
def testar(request, organizacao, membro):
    """Goes through the provider and back without signing anyone in, to see what it says."""
    conta = get_object_or_404(ContaDaEmpresa.objects.select_related("organizacao"), organizacao=organizacao)
    oidc.esquecer(conta.emissor)
    try:
        return redirect(oidc.comecar(request, conta, _volta(request, organizacao), teste=True, outra=True))
    except oidc.FalhaDoProvedor as falha:
        messages.error(request, _("O teste não passou: %(motivo)s") % {"motivo": falha})
        return redirect("sso:configurar", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="sso", admin=True)
def adicionar_dominio(request, organizacao, membro):
    form = DominioForm(request.POST)
    try:
        if form.is_valid():
            dominios.adicionar(organizacao, form.cleaned_data["nome"], request.user)
            messages.success(request, _("Domínio adicionado. Crie o registro no DNS e confira."))
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    return redirect("sso:configurar", slug=organizacao.slug)


@require_POST
@com_organizacao(modulo="sso", admin=True)
def dominio(request, organizacao, membro, pk):
    alvo = get_object_or_404(Dominio, organizacao=organizacao, pk=pk)
    try:
        if request.POST.get("acao") == "apagar":
            dominios.apagar(alvo, request.user)
            messages.success(request, _("Domínio %(nome)s apagado.") % {"nome": alvo.nome})
        else:
            dominios.conferir(alvo, request.user)
            messages.success(request, _("Domínio %(nome)s confirmado.") % {"nome": alvo.nome})
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    return redirect("sso:configurar", slug=organizacao.slug)


# Signing in, for anyone


def _volta(request, organizacao):
    return request.build_absolute_uri(reverse("sso:retorno", args=[organizacao.slug]))


def _proximo(request, valor):
    """Where to go after signing in, when it is an address of this site."""
    if url_has_allowed_host_and_scheme(valor, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return valor
    return ""


def _organizacao(request, slug):
    """The organization of a sign-in page: with the module on, and on its own domain only its own."""
    organizacao = get_object_or_404(Organizacao.objects.select_related("plano"), slug=slug)
    do_dominio = getattr(request, "organizacao_do_dominio", None)
    if not ligado(organizacao, "sso") or (do_dominio is not None and do_dominio != organizacao):
        raise Http404
    return organizacao


def _recusada(request, organizacao, recusa, proximo=""):
    return render(
        request,
        "sso/recusada.html",
        {
            "mensagem": str(recusa),
            "de_novo": _endereco_de_entrada(organizacao, proximo, outra=True),
            "marca": replace(marca_da(organizacao, organizacao), logo=""),
        },
        status=403,
    )


def _endereco_de_entrada(organizacao, proximo="", outra=False):
    campos = {"next": proximo} if proximo else {}
    if outra:
        campos["outra"] = "1"
    url = reverse("sso:entrar", args=[organizacao.slug])
    return f"{url}?{urlencode(campos)}" if campos else url


@require_GET
@never_cache
def entrar(request, slug):
    """Sends the person to their company's provider."""
    organizacao = _organizacao(request, slug)
    conta = servicos.conta_ativa(organizacao)
    if conta is None:
        raise Http404
    proximo = _proximo(request, request.GET.get("next", ""))
    try:
        return redirect(
            oidc.comecar(
                request, conta, _volta(request, organizacao), proximo=proximo, outra=request.GET.get("outra") == "1"
            )
        )
    except oidc.FalhaDoProvedor as falha:
        oidc.logger.warning("Company sign-in could not start for %s: %s", organizacao.slug, falha)
        return _recusada(request, organizacao, _("O provedor da empresa não respondeu. Tente de novo em instantes."), proximo)


@require_GET
@never_cache
def retorno(request, slug):
    """Where the provider sends the person back."""
    organizacao = _organizacao(request, slug)
    conta = _conta(organizacao)
    if conta is None:
        raise Http404
    proximo = ""
    try:
        pedido = oidc.tirar_pedido(request, conta)
        proximo = pedido["proximo"]
        if pedido["teste"]:
            return _terminar_teste(request, conta, pedido)
        if not conta.ativa:
            raise EntradaRecusada(_("A entrada com a conta da empresa foi desligada."))
        identidade = oidc.terminar(request, conta, pedido)
        usuario, senha_desligada = servicos.receber(conta, identidade)
    except EntradaRecusada as recusa:
        return _recusada(request, organizacao, recusa, proximo)
    login(request, usuario, backend=BACKEND)
    servicos.marcar_sessao(request, organizacao)
    if senha_desligada:
        messages.warning(
            request,
            _(
                "O e-mail desta conta nunca tinha sido confirmado, então a senha antiga deixou de valer. Para ter uma "
                "de novo, use “Esqueceu sua senha?” na página de entrada."
            ),
        )
    return redirect(proximo or reverse("trabalho:painel", args=[organizacao.slug]))


def _terminar_teste(request, conta, pedido):
    """An admin's test: says who would come in, and signs nobody in."""
    try:
        identidade = oidc.terminar(request, conta, pedido)
        servicos.conferir_dominio(conta, identidade)
    except EntradaRecusada as recusa:
        messages.error(
            request, _("O teste não passou: %(motivo)s") % {"motivo": " ".join(filter(None, [str(recusa), recusa.detalhe]))}
        )
    else:
        servicos.registrar_teste(conta)
        messages.success(
            request,
            _("Funcionou: o provedor reconheceu %(nome)s, com o e-mail %(email)s.")
            % {"nome": identidade.nome or identidade.email, "email": identidade.email},
        )
    return redirect("sso:configurar", slug=conta.organizacao.slug)


@never_cache
def pelo_email(request):
    """For who does not know their organization's address: the email's domain says which provider to go to."""
    proximo = _proximo(request, request.POST.get("next") or request.GET.get("next", ""))
    contexto = {"proximo": proximo, "email": request.POST.get("email", "")}
    if request.method == "POST":
        conta = servicos.conta_do_email(contexto["email"])
        do_dominio = getattr(request, "organizacao_do_dominio", None)
        if conta is None or (do_dominio is not None and do_dominio != conta.organizacao):
            contexto["erro"] = _("Nenhuma empresa com esse domínio de e-mail entra por aqui. Use e-mail e senha.")
        else:
            try:
                return redirect(
                    oidc.comecar(
                        request,
                        conta,
                        _volta(request, conta.organizacao),
                        proximo=proximo,
                        email=contexto["email"].strip(),
                    )
                )
            except oidc.FalhaDoProvedor as falha:
                oidc.logger.warning("Company sign-in could not start for %s: %s", conta.organizacao.slug, falha)
                contexto["erro"] = _("O provedor da empresa não respondeu. Tente de novo em instantes.")
    return render(request, "sso/pelo_email.html", contexto)


# What the core asks (see modulos/registro.py)


def entradas(request):
    """The button on the sign-in page."""
    proximo = _proximo(request, request.GET.get("next", ""))
    do_dominio = getattr(request, "organizacao_do_dominio", None)
    if do_dominio is not None:
        if servicos.conta_ativa(do_dominio):
            yield _("Entrar com a conta da empresa"), _endereco_de_entrada(do_dominio, proximo)
    elif ContaDaEmpresa.objects.filter(ativa=True).exists():
        url = reverse("sso-geral:pelo_email")
        yield _("Entrar com a conta da empresa"), f"{url}?{urlencode({'next': proximo})}" if proximo else url


def conferir_entrada(request, membro):
    if not servicos.precisa_entrar(request, membro):
        return None
    organizacao = membro.organizacao
    if request.headers.get("HX-Request"):
        return HttpResponseClientRedirect(_endereco_de_entrada(organizacao, reverse("trabalho:painel", args=[organizacao.slug])))
    return redirect(_endereco_de_entrada(organizacao, request.get_full_path() if request.method == "GET" else ""))
