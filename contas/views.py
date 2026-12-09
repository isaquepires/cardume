"""The person's own account page: name, sign-in settings, and their data (export and erasure)."""

import json

from django import forms
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_POST

from . import servicos


class NomeForm(forms.Form):
    nome = forms.CharField(label=gettext_lazy("Seu nome"), max_length=150)


class ApagarContaForm(forms.Form):
    email = forms.EmailField(label=gettext_lazy("Digite seu e-mail para confirmar"))
    senha = forms.CharField(label=gettext_lazy("Sua senha"), strip=False, widget=forms.PasswordInput)

    def __init__(self, *args, usuario, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario = usuario
        # an account with no password (made by an operator, or later through single sign-on) confirms with the email
        if not usuario.has_usable_password():
            del self.fields["senha"]

    def clean_email(self):
        email = self.cleaned_data["email"]
        if email.strip().lower() != self.usuario.email.lower():
            raise ValidationError(_("Não é o e-mail desta conta."))
        return email

    def clean_senha(self):
        senha = self.cleaned_data["senha"]
        if not self.usuario.check_password(senha):
            raise ValidationError(_("Senha incorreta."))
        return senha


def _pagina(request, form_nome=None, form_apagar=None):
    usuario = request.user
    return render(
        request,
        "contas/conta.html",
        {
            "form_nome": form_nome or NomeForm(initial={"nome": usuario.nome}),
            "form_apagar": form_apagar or ApagarContaForm(usuario=usuario),
            "impedem": servicos.organizacoes_que_impedem(usuario),
            "somem": servicos.organizacoes_que_somem(usuario),
        },
    )


@login_required
def conta(request):
    if request.method == "POST":
        form = NomeForm(request.POST)
        if form.is_valid():
            request.user.nome = form.cleaned_data["nome"].strip()
            request.user.save(update_fields=["nome"])
            messages.success(request, _("Nome salvo."))
            return redirect("contas:conta")
        return _pagina(request, form_nome=form)
    return _pagina(request)


@login_required
def exportar(request):
    """Downloads everything Cardume keeps about the person, as JSON."""
    dados = json.dumps(servicos.exportar_dados(request.user), cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
    resposta = HttpResponse(dados, content_type="application/json; charset=utf-8")
    nome = f"meus-dados-{timezone.localdate():%Y-%m-%d}.json"
    resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    resposta["Cache-Control"] = "no-store"
    return resposta


@require_POST
@login_required
def apagar(request):
    form = ApagarContaForm(request.POST, usuario=request.user)
    if not form.is_valid():
        return _pagina(request, form_apagar=form)
    try:
        servicos.apagar_conta(request.user)
    except ValidationError as erro:
        messages.error(request, " ".join(erro.messages))
        return redirect("contas:conta")
    logout(request)
    messages.success(request, _("Sua conta foi apagada."))
    return redirect("account_login")
