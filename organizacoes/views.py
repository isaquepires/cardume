from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_POST

from . import servicos
from .acesso import com_organizacao
from .models import Membro


class OrganizacaoForm(forms.Form):
    nome = forms.CharField(label=gettext_lazy("Nome da organização"), max_length=120)


class NovoMembroForm(forms.Form):
    email = forms.EmailField(label=gettext_lazy("E-mail da pessoa"))
    papel = forms.ChoiceField(label=gettext_lazy("Papel"), choices=Membro.Papel.choices, initial=Membro.Papel.MEMBRO)


@login_required
def inicio(request):
    participacoes = list(
        Membro.objects.filter(usuario=request.user).select_related("organizacao").order_by("organizacao__nome")
    )
    if not participacoes:
        return redirect("nova_organizacao")
    if len(participacoes) == 1:
        return redirect("trabalho:painel", slug=participacoes[0].organizacao.slug)
    return render(request, "organizacoes/inicio.html", {"participacoes": participacoes})


@login_required
def nova_organizacao(request):
    form = OrganizacaoForm(request.POST or None)
    if form.is_valid():
        organizacao = servicos.criar_organizacao(form.cleaned_data["nome"], request.user)
        messages.success(request, _("Organização %(nome)s criada. Comece criando um fluxo.") % {"nome": organizacao})
        return redirect("trabalho:painel", slug=organizacao.slug)
    return render(request, "organizacoes/nova.html", {"form": form})


@com_organizacao()
def membros(request, organizacao, membro):
    form = NovoMembroForm()
    if request.method == "POST":
        if not membro.e_admin:
            raise PermissionDenied(_("Só administradores gerenciam membros."))
        form = NovoMembroForm(request.POST)
        if form.is_valid():
            try:
                novo = servicos.adicionar_membro(organizacao, form.cleaned_data["email"], form.cleaned_data["papel"])
            except ValidationError as erro:
                form.add_error("email", erro)
            else:
                messages.success(request, _("%(pessoa)s entrou na organização.") % {"pessoa": novo.usuario})
                return redirect("membros", slug=organizacao.slug)
    lista = organizacao.membros.select_related("usuario").order_by("usuario__nome", "usuario__email")
    return render(
        request, "organizacoes/membros.html", {"membros": lista, "form": form, "papeis": Membro.Papel.choices}
    )


@require_POST
@com_organizacao(admin=True)
def alterar_membro(request, organizacao, membro, pk):
    alvo = get_object_or_404(Membro, pk=pk, organizacao=organizacao)
    try:
        if request.POST.get("acao") == "remover":
            servicos.remover_membro(alvo)
            messages.success(request, _("%(pessoa)s saiu da organização.") % {"pessoa": alvo.usuario})
        else:
            servicos.alterar_papel(alvo, request.POST.get("papel", ""))
            messages.success(
                request,
                _("%(pessoa)s agora é %(papel)s.") % {"pessoa": alvo.usuario, "papel": alvo.get_papel_display().lower()},
            )
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
    return redirect("membros", slug=organizacao.slug)
