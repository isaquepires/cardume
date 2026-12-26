from django import forms
from django.utils.translation import gettext_lazy as _

from sso.forms import opcoes_sem_admin


class OpcoesForm(forms.Form):
    """The profile of who comes in, and the one of each group."""

    acesso = forms.ChoiceField(label=_("Perfil de quem entra pelo diretório"))

    def __init__(self, *args, diretorio, **kwargs):
        super().__init__(*args, **kwargs)
        self.grupos = list(diretorio.grupos.select_related("perfil"))
        opcoes = opcoes_sem_admin(diretorio.organizacao)
        self.fields["acesso"].choices = opcoes
        self.initial["acesso"] = diretorio.valor_do_acesso
        for grupo in self.grupos:
            nome = f"grupo-{grupo.pk}"
            self.fields[nome] = forms.ChoiceField(
                label=grupo.nome, required=False, choices=[("", _("Não muda o perfil")), *opcoes]
            )
            self.initial[nome] = grupo.valor_do_acesso

    def acessos_dos_grupos(self):
        """(group, the profile chosen for it)"""
        return [(grupo, self.cleaned_data[f"grupo-{grupo.pk}"]) for grupo in self.grupos]

    def campos_dos_grupos(self):
        return [(grupo, self[f"grupo-{grupo.pk}"]) for grupo in self.grupos]
