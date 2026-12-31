from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.core.validators import RegexValidator
from django.db.models import Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_POST

from modulos.registro import disponiveis, instalados, ligado

from . import auditoria, permissoes, servicos, vocabulario
from .acesso import com_organizacao
from .marca import COR_PADRAO, validar_cor, validar_logo
from .models import Convite, Equipe, Logo, Membro, Perfil
from .recursos import RECURSOS


class OrganizacaoForm(forms.Form):
    nome = forms.CharField(label=gettext_lazy("Nome da organização"), max_length=120)


class NovoMembroForm(forms.Form):
    email = forms.EmailField(label=gettext_lazy("E-mail da pessoa"))
    papel = forms.ChoiceField(label=gettext_lazy("Perfil de acesso"), initial=Membro.Papel.MEMBRO)

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["papel"].choices = servicos.opcoes_de_acesso(organizacao)


class PerfilForm(forms.Form):
    nome = forms.CharField(label=gettext_lazy("Nome do perfil"), max_length=60)
    permissoes = forms.MultipleChoiceField(required=False)

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.grupos = permissoes.grupos(organizacao)
        self.fields["permissoes"].choices = [
            (permissao.codigo, permissao.titulo) for _titulo, lista in self.grupos for permissao in lista
        ]


class EquipeForm(forms.Form):
    nome = forms.CharField(
        label=gettext_lazy("Nome da equipe"), max_length=60, widget=forms.TextInput(attrs={"placeholder": gettext_lazy("Ex.: Comercial")})
    )
    pessoas = forms.ModelMultipleChoiceField(
        label=gettext_lazy("Pessoas da equipe"), queryset=None, required=False, widget=forms.CheckboxSelectMultiple
    )

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pessoas"].queryset = (
            get_user_model().objects.filter(participacoes__organizacao=organizacao).order_by("nome", "email")
        )


@login_required
def inicio(request):
    do_dominio = request.organizacao_do_dominio
    if do_dominio is not None:
        if Membro.objects.filter(organizacao=do_dominio, usuario=request.user).exists():
            return redirect("trabalho:painel", slug=do_dominio.slug)
        return render(request, "organizacoes/sem_acesso.html", status=403)
    participacoes = list(
        Membro.objects.filter(usuario=request.user).select_related("organizacao").order_by("organizacao__nome")
    )
    convites = []
    if request.user.email_confirmado:
        convites = list(
            Convite.objects.pendentes().filter(email=request.user.email.lower()).select_related("organizacao")
        )
    if not participacoes and not convites:
        return redirect("nova_organizacao")
    if len(participacoes) == 1 and not convites:
        return redirect("trabalho:painel", slug=participacoes[0].organizacao.slug)
    return render(request, "organizacoes/inicio.html", {"participacoes": participacoes, "convites": convites})


@login_required
def nova_organizacao(request):
    if request.organizacao_do_dominio is not None:
        raise Http404  # an organization's own domain only serves that organization
    form = OrganizacaoForm(request.POST or None)
    if form.is_valid():
        organizacao = servicos.criar_organizacao(form.cleaned_data["nome"], request.user)
        messages.success(request, _("Organização %(nome)s criada. Comece criando um fluxo.") % {"nome": organizacao})
        return redirect("trabalho:painel", slug=organizacao.slug)
    return render(request, "organizacoes/nova.html", {"form": form})


@com_organizacao()
def membros(request, organizacao, membro):
    form = NovoMembroForm(organizacao=organizacao)
    if request.method == "POST":
        if not membro.e_admin:
            raise PermissionDenied(_("Só administradores gerenciam membros."))
        form = NovoMembroForm(request.POST, organizacao=organizacao)
        if form.is_valid():
            try:
                novo = servicos.convidar(organizacao, form.cleaned_data["email"], form.cleaned_data["papel"], por=request.user)
            except ValidationError as erro:
                form.add_error("email", erro)
            else:
                if isinstance(novo, Convite):
                    _mandar_convite(request, novo)
                else:
                    servicos.avisar_entrada(novo, request.build_absolute_uri(reverse("trabalho:painel", args=[organizacao.slug])), por=request.user)
                    messages.success(request, _("%(pessoa)s entrou na organização.") % {"pessoa": novo.usuario})
                return redirect("membros", slug=organizacao.slug)
    lista = organizacao.membros.select_related("usuario", "perfil").order_by("usuario__nome", "usuario__email")
    convites = []
    if membro.e_admin:
        convites = [
            (convite, request.build_absolute_uri(reverse("convite", args=[convite.chave])))
            for convite in organizacao.convites.pendentes().select_related("perfil").order_by("email")
        ]
    contexto = {"membros": lista, "form": form, "papeis": servicos.opcoes_de_acesso(organizacao), "convites": convites}
    if organizacao.recursos["equipes"]:
        contexto["equipes"] = organizacao.equipes.prefetch_related("pessoas")
    return render(request, "organizacoes/membros.html", contexto)


def _mandar_convite(request, convite):
    endereco = request.build_absolute_uri(reverse("convite", args=[convite.chave]))
    if servicos.enviar_convite(convite, endereco):
        messages.success(request, _("Convite enviado para %(email)s.") % {"email": convite.email})
    else:
        messages.warning(
            request,
            _("O convite para %(email)s está salvo, mas o e-mail não saiu. Copie o link abaixo e mande você mesmo.")
            % {"email": convite.email},
        )


@require_POST
@com_organizacao(admin=True)
def alterar_convite(request, organizacao, membro, pk):
    """Sends an invitation again, for another DIAS_DO_CONVITE days, or cancels it."""
    convite = get_object_or_404(Convite, pk=pk, organizacao=organizacao)
    if request.POST.get("acao") == "cancelar":
        servicos.cancelar_convite(convite, por=request.user)
        messages.success(request, _("Convite de %(email)s cancelado.") % {"email": convite.email})
    else:
        servicos.renovar_convite(convite, por=request.user)
        _mandar_convite(request, convite)
    return redirect("membros", slug=organizacao.slug)


def convite(request, chave):
    """An invitation's page: who invites, to what, and a button to accept for whoever signed in with its email."""
    convite = Convite.objects.select_related("organizacao", "convidado_por", "perfil").filter(chave=chave).first()
    do_dominio = request.organizacao_do_dominio
    if convite is None or convite.vencido or (do_dominio is not None and do_dominio != convite.organizacao):
        return render(request, "organizacoes/convite.html", {"invalido": True}, status=404)
    contexto = {"convite": convite, "proximo": request.get_full_path()}
    if request.user.is_authenticated and request.method == "POST":
        try:
            servicos.aceitar_convite(convite, request.user)
        except ValidationError as erro:
            messages.error(request, " ".join(erro.messages))
        else:
            messages.success(request, _("Você entrou em %(organizacao)s.") % {"organizacao": convite.organizacao.nome})
            return redirect("trabalho:painel", slug=convite.organizacao.slug)
    return render(request, "organizacoes/convite.html", contexto)


@require_POST
@com_organizacao(admin=True)
def alterar_membro(request, organizacao, membro, pk):
    alvo = get_object_or_404(Membro, pk=pk, organizacao=organizacao)
    try:
        if request.POST.get("acao") == "remover":
            servicos.remover_membro(alvo, por=request.user)
            messages.success(request, _("%(pessoa)s saiu da organização.") % {"pessoa": alvo.usuario})
        else:
            servicos.alterar_papel(alvo, request.POST.get("papel", ""), por=request.user)
            messages.success(
                request, _("%(pessoa)s agora tem o perfil %(perfil)s.") % {"pessoa": alvo.usuario, "perfil": alvo.acesso}
            )
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    return redirect("membros", slug=organizacao.slug)


@com_organizacao(admin=True, recurso="equipes")
def equipe(request, organizacao, membro, pk=None):
    """Creates (without `pk`), edits or deletes a team."""
    atual = get_object_or_404(Equipe, pk=pk, organizacao=organizacao) if pk else None
    if atual and request.method == "POST" and request.POST.get("acao") == "apagar":
        servicos.apagar_equipe(atual, por=request.user)
        messages.success(request, _("Equipe %(nome)s apagada.") % {"nome": atual.nome})
        return redirect("membros", slug=organizacao.slug)
    inicial = {"nome": atual.nome, "pessoas": atual.pessoas.all()} if atual else {}
    form = EquipeForm(request.POST or None, initial=inicial, organizacao=organizacao)
    if form.is_valid():
        try:
            salva = servicos.salvar_equipe(organizacao, **form.cleaned_data, equipe=atual, por=request.user)
        except ValidationError as erro:
            form.add_error("nome", erro)
        else:
            messages.success(request, _("Equipe %(nome)s salva.") % {"nome": salva.nome})
            return redirect("membros", slug=organizacao.slug)
    fluxos = atual.fluxos.order_by("nome") if atual else []
    return render(request, "organizacoes/equipe.html", {"form": form, "equipe": atual, "fluxos": fluxos})


def _tabela_de_perfis(organizacao):
    """What each profile may do: the columns are the profiles, the rows the permissions, by group."""
    perfis = list(organizacao.perfis.annotate(total=Count("membros")))
    prontos = [(papel.label, permissoes.do_papel(papel.value), None) for papel in servicos.PAPEIS_PRONTOS]
    colunas = [*prontos, *((perfil.nome, set(perfil.permissoes), perfil) for perfil in perfis)]
    grupos = [
        (titulo, [(permissao, [permissao.codigo in pode for _nome, pode, _perfil in colunas]) for permissao in lista])
        for titulo, lista in permissoes.grupos(organizacao)
    ]
    return colunas, grupos


@com_organizacao(admin=True)
def perfis(request, organizacao, membro):
    colunas, grupos = _tabela_de_perfis(organizacao)
    return render(request, "organizacoes/perfis.html", {"colunas": colunas, "grupos": grupos})


@com_organizacao(admin=True)
def perfil(request, organizacao, membro, pk=None):
    """Creates (without `pk`), edits or deletes a custom profile."""
    atual = get_object_or_404(Perfil, pk=pk, organizacao=organizacao) if pk else None
    inicial = {"nome": atual.nome, "permissoes": atual.permissoes} if atual else {}
    form = PerfilForm(initial=inicial, organizacao=organizacao)
    if request.method == "POST":
        try:
            if atual and request.POST.get("acao") == "apagar":
                servicos.apagar_perfil(atual, por=request.user)
                messages.success(request, _("Perfil %(nome)s apagado.") % {"nome": atual.nome})
                return redirect("perfis", slug=organizacao.slug)
            form = PerfilForm(request.POST, organizacao=organizacao)
            if form.is_valid():
                nome, codigos = form.cleaned_data["nome"], form.cleaned_data["permissoes"]
                if atual:
                    servicos.alterar_perfil(atual, nome, codigos, por=request.user)
                else:
                    atual = servicos.criar_perfil(organizacao, nome, codigos, por=request.user)
                messages.success(request, _("Perfil %(nome)s salvo.") % {"nome": atual.nome})
                return redirect("perfis", slug=organizacao.slug)
        except ValidationError as erro:
            if form.is_bound:
                form.add_error("nome", erro)
            else:
                messages.error(request, " ".join(erro.messages))
    marcadas = set(form["permissoes"].value() or [])
    total = atual.membros.count() if atual else 0
    contexto = {"form": form, "perfil": atual, "marcadas": marcadas, "pessoas_com_o_perfil": total}
    return render(request, "organizacoes/perfil.html", contexto)


PALAVRA = RegexValidator(r"^[^\W\d_]+(?:[ -][^\W\d_]+)*$", _("Use só letras, espaços e hífens."))


class VocabularioForm(forms.Form):
    """The organization's words for "card" and "flow", singular and plural, in each language; `<language>__<key>`."""

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        atual = organizacao.vocabulario or {}
        for idioma, padrao in vocabulario.PADRAO.items():
            for chave in vocabulario.CHAVES:
                nome = f"{idioma}__{chave}"
                # the label is the interface's own word, out of the translations, so the swap never touches it
                self.fields[nome] = forms.CharField(
                    label=padrao[chave],
                    required=False,
                    max_length=30,
                    validators=[PALAVRA],
                    widget=forms.TextInput(attrs={"placeholder": padrao[chave], "lang": idioma}),
                )
                self.initial[nome] = atual.get(idioma, {}).get(chave, "")

    def clean(self):
        dados = super().clean()
        for idioma in vocabulario.PADRAO:
            for um, varios in (("card", "cards"), ("fluxo", "fluxos")):
                if bool(dados.get(f"{idioma}__{um}")) != bool(dados.get(f"{idioma}__{varios}")):
                    self.add_error(f"{idioma}__{varios}", _("Preencha a palavra no singular e no plural, ou deixe as duas vazias."))
        return dados

    def idiomas(self):
        """For the template: (language name, its fields)."""
        nomes = dict(settings.LANGUAGES)
        return [
            (nomes.get(idioma, idioma), [self[f"{idioma}__{chave}"] for chave in vocabulario.CHAVES])
            for idioma in vocabulario.PADRAO
        ]

    def vocabulario(self):
        return {
            idioma: {chave: self.cleaned_data[f"{idioma}__{chave}"] for chave in vocabulario.CHAVES}
            for idioma in vocabulario.PADRAO
        }


class MarcaForm(forms.Form):
    nome = forms.CharField(label=gettext_lazy("Nome da organização"), max_length=120)
    cor = forms.CharField(
        label=gettext_lazy("Cor principal"),
        required=False,
        widget=forms.TextInput(attrs={"type": "color"}),
        help_text=gettext_lazy("Usada nos botões, nos links e no item escolhido do menu."),
    )
    cor_padrao = forms.BooleanField(label=gettext_lazy("Usar a cor padrão"), required=False)
    logo = forms.FileField(
        label=gettext_lazy("Logo"),
        required=False,
        widget=forms.FileInput(attrs={"accept": "image/png,image/jpeg,image/webp,image/svg+xml"}),
        help_text=gettext_lazy("PNG, JPEG, WebP ou SVG, até 256 KB. Aparece no topo, no lugar do nome."),
    )
    remover_logo = forms.BooleanField(label=gettext_lazy("Remover o logo"), required=False)

    def __init__(self, *args, organizacao, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["nome"].initial = organizacao.nome
        self.fields["cor_padrao"].initial = not organizacao.cor
        self.fields["cor"].initial = organizacao.cor or settings.MARCA_COR or COR_PADRAO
        if not organizacao.versao_do_logo:
            del self.fields["remover_logo"]

    def clean_cor(self):
        if self.data.get(self.add_prefix("cor_padrao")):
            return ""
        return validar_cor(self.cleaned_data["cor"] or "")

    def clean_logo(self):
        arquivo = self.cleaned_data["logo"]
        if arquivo:
            validar_logo(arquivo)
            arquivo.seek(0)
        return arquivo


@com_organizacao(admin=True)
def auditoria_da_organizacao(request, organizacao, membro):
    """The organization's audit log, newest first, filtered by action."""
    acao = request.GET.get("acao", "")
    registros = organizacao.auditoria.select_related("autor", "pessoa")
    if acao in dict(auditoria.acoes()):
        registros = registros.filter(acao=acao)
    pagina = Paginator(registros, 50).get_page(request.GET.get("pagina"))
    linhas = [
        {
            "registro": registro,
            "quem": auditoria.quem(registro),
            "frase": auditoria.frase(registro),
            "detalhes": auditoria.detalhes(registro),
        }
        for registro in pagina
    ]
    return render(
        request,
        "organizacoes/auditoria.html",
        {"pagina": pagina, "linhas": linhas, "acao": acao, "acoes": auditoria.acoes()},
    )


@com_organizacao(admin=True)
def configuracoes(request, organizacao, membro):
    form = MarcaForm(organizacao=organizacao)
    form_vocabulario = VocabularioForm(organizacao=organizacao)
    if request.method == "POST" and request.POST.get("secao") == "vocabulario":
        form_vocabulario = VocabularioForm(request.POST, organizacao=organizacao)
        if form_vocabulario.is_valid():
            servicos.alterar_vocabulario(organizacao, form_vocabulario.vocabulario(), por=request.user)
            messages.success(request, _("Vocabulário salvo."))
            return redirect("configuracoes", slug=organizacao.slug)
    if request.method == "POST" and request.POST.get("secao") == "recursos":
        servicos.escolher_recursos(organizacao, request.POST.getlist("recursos"), por=request.user)
        messages.success(request, _("Recursos salvos."))
        return redirect("configuracoes", slug=organizacao.slug)
    if request.method == "POST" and request.POST.get("secao") == "modulos":
        try:
            servicos.escolher_modulos(organizacao, request.POST.getlist("modulos"), por=request.user)
        except ValidationError as erro:
            messages.error(request, " ".join(erro.messages))
        else:
            messages.success(request, _("Módulos salvos."))
        return redirect("configuracoes", slug=organizacao.slug)
    if request.method == "POST":
        form = MarcaForm(request.POST, request.FILES, organizacao=organizacao)
        if form.is_valid():
            dados = form.cleaned_data
            servicos.alterar_marca(
                organizacao,
                nome=dados["nome"],
                cor=dados["cor"],
                logo=dados["logo"],
                remover_logo=dados.get("remover_logo", False),
                por=request.user,
            )
            messages.success(request, _("Marca salva."))
            return redirect("configuracoes", slug=organizacao.slug)
    do_plano = disponiveis(organizacao)
    modulos = [(modulo, modulo in do_plano, ligado(organizacao, modulo.codigo)) for modulo in instalados()]
    contexto = {
        "form": form,
        "form_vocabulario": form_vocabulario,
        "modulos": modulos,
        "algum_no_plano": bool(do_plano),
        "recursos": [(recurso, organizacao.recursos[recurso.codigo]) for recurso in RECURSOS],
        "dominios_proprios": settings.DOMINIOS_PROPRIOS,
    }
    return render(request, "organizacoes/configuracoes.html", contexto)


def logo(request, slug, versao):
    """The organization's logo. Its address carries the version, so browsers keep it for good. On the organization's
    own domain anyone sees it, since it shows on the sign-in page; elsewhere, only its members."""
    do_dominio = request.organizacao_do_dominio
    if do_dominio is not None and do_dominio.slug == slug:
        return servir_logo(do_dominio, versao)
    return _logo_para_membros(request, slug=slug, versao=versao)


@com_organizacao()
def _logo_para_membros(request, organizacao, membro, versao):
    return servir_logo(organizacao, versao)


def servir_logo(organizacao, versao, rota="logo"):
    """The logo's file; an old version's address leads to the current one, at the same route."""
    imagem = Logo.objects.filter(organizacao=organizacao).first()
    if imagem is None:
        raise Http404
    if versao != organizacao.versao_do_logo:
        return redirect(rota, slug=organizacao.slug, versao=organizacao.versao_do_logo)
    resposta = HttpResponse(bytes(imagem.conteudo), content_type=imagem.tipo)
    resposta["Cache-Control"] = "private, max-age=31536000, immutable"
    # an SVG can carry scripts: opened on its own, it runs sandboxed, with nothing to load
    resposta["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    return resposta
