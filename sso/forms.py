import uuid

from django import forms
from django.utils.translation import gettext_lazy as _

from modulos.rede import DestinoRecusado
from organizacoes import servicos as organizacoes
from organizacoes.models import Membro

from . import oidc
from .models import ContaDaEmpresa


class DominioForm(forms.Form):
    nome = forms.CharField(
        label=_("Domínio dos e-mails da empresa"),
        max_length=253,
        widget=forms.TextInput(attrs={"placeholder": "suaempresa.com.br", "autocapitalize": "none", "spellcheck": "false"}),
    )


class ContaForm(forms.ModelForm):
    """The provider's setup, with the fields its kind needs. The secret is never shown back: left empty, the one saved
    stays."""

    segredo = forms.CharField(
        label=_("Segredo do cliente"),
        max_length=500,
        strip=True,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "off"}),
    )

    class Meta:
        model = ContaDaEmpresa
        fields = ["emissor", "cliente", "segredo"]

    def __init__(self, *args, organizacao, tipo, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.organizacao = organizacao
        self.tipo = tipo
        self.antes = (self.instance.tipo, self.instance.emissor)
        self.mesmo_tipo = self.instance.pk is not None and self.instance.tipo == tipo
        if not self.mesmo_tipo:
            self.initial.pop("cliente", None)
            self.initial.pop("emissor", None)
        if tipo == ContaDaEmpresa.Tipo.GOOGLE:
            del self.fields["emissor"]
        elif tipo == ContaDaEmpresa.Tipo.MICROSOFT:
            self.fields["emissor"].label = _("ID do diretório (locatário)")
            self.fields["emissor"].help_text = _("Na visão geral do aplicativo no Entra, com a forma 00000000-0000-….")
            self.initial["emissor"] = self._diretorio(self.initial.get("emissor", ""))
        else:
            self.fields["emissor"].help_text = _(
                "O “issuer” do provedor, como https://login.suaempresa.com.br. O Cardume lê o resto da configuração dele."
            )
        self.fields["cliente"].widget.attrs.update(autocomplete="off", spellcheck="false")
        if self.mesmo_tipo and self.instance.segredo:
            self.fields["segredo"].required = False
            self.fields["segredo"].help_text = _("Já guardado. Preencha só para trocar.")

    @staticmethod
    def _diretorio(emissor):
        partes = emissor.split("/")
        return partes[3] if len(partes) > 3 else ""

    @property
    def emissor_mudou(self):
        return self.antes != (self.instance.tipo, self.instance.emissor)

    def clean_emissor(self):
        emissor = self.cleaned_data["emissor"].strip()
        if self.tipo == ContaDaEmpresa.Tipo.MICROSOFT:
            try:
                # "common" and the like would accept accounts of any company
                return oidc.EMISSOR_DA_MICROSOFT.format(diretorio=uuid.UUID(emissor))
            except ValueError:
                raise forms.ValidationError(_("O ID do diretório tem a forma 00000000-0000-0000-0000-000000000000.")) from None
        emissor = emissor.removesuffix("/.well-known/openid-configuration")
        try:
            oidc.saida.verificar(emissor)
        except DestinoRecusado as recusa:
            raise forms.ValidationError(str(recusa)) from None
        return emissor

    def clean_segredo(self):
        return self.cleaned_data["segredo"] or (self.instance.segredo if self.mesmo_tipo else "")

    def clean(self):
        dados = super().clean()
        if self.tipo == ContaDaEmpresa.Tipo.GOOGLE:
            dados["emissor"] = oidc.EMISSOR_DO_GOOGLE
        if dados.get("emissor") and not self.errors:
            oidc.esquecer(dados["emissor"])
            try:
                oidc.configuracao(dados["emissor"])
            except oidc.FalhaDoProvedor as falha:
                self.add_error(
                    "emissor" if "emissor" in self.fields else None,
                    _("Não deu para ler a configuração do provedor: %(motivo)s") % {"motivo": falha},
                )
        return dados

    def _post_clean(self):
        self.instance.tipo = self.tipo
        if self.cleaned_data.get("emissor"):
            self.instance.emissor = self.cleaned_data["emissor"]
        super()._post_clean()


class OpcoesForm(forms.ModelForm):
    acesso = forms.ChoiceField(label=_("Perfil de quem entra assim"), required=False)

    class Meta:
        model = ContaDaEmpresa
        fields = ["ativa", "obrigatoria", "entrada_automatica"]
        labels = {
            "ativa": _("Deixar as pessoas entrarem com a conta da empresa"),
            "obrigatoria": _("Exigir a conta da empresa para ver a organização"),
            "entrada_automatica": _("Quem entrar com a conta da empresa passa a fazer parte da organização, sem convite"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # joining as an admin takes someone's decision
        self.fields["acesso"].choices = [
            opcao
            for opcao in organizacoes.opcoes_de_acesso(self.instance.organizacao)
            if opcao[0] != Membro.Papel.ADMIN
        ]
        self.initial["acesso"] = self.instance.valor_do_acesso

    def clean(self):
        dados = super().clean()
        if dados.get("ativa") and not self.instance.testada_em:
            self.add_error("ativa", _("Teste a entrada antes de ligar."))
        if dados.get("ativa") and not self.instance.dominios:
            self.add_error("ativa", _("Confirme um domínio antes de ligar."))
        if dados.get("obrigatoria") and not dados.get("ativa"):
            self.add_error("obrigatoria", _("Só dá para exigir com a entrada ligada."))
        return dados

    def save(self, commit=True):
        if self.cleaned_data.get("acesso"):
            self.instance.papel, self.instance.perfil = organizacoes.ler_acesso(
                self.instance.organizacao, self.cleaned_data["acesso"]
            )
        return super().save(commit)
