from django.utils.translation import gettext_lazy as _

from modulos.campos.formularios import CampoFormBase, ValoresForm, campo_do_form, formset_de_opcoes

from .models import Campo, Opcao

__all__ = ["CampoForm", "OpcoesFormSet", "ValoresForm", "campo_do_form"]


class CampoForm(CampoFormBase):
    NOME_REPETIDO = _("Este fluxo já tem um campo com esse nome.")
    TIPO_EM_USO = _("Este campo já tem valores nos cards. Para usar outro tipo, crie um campo novo.")

    class Meta:
        model = Campo
        fields = ["nome", "tipo", "no_quadro", "somar", "ordem"]

    def __init__(self, *args, fluxo, **kwargs):
        self.fluxo = fluxo
        super().__init__(*args, **kwargs)
        self.instance.fluxo = fluxo
        self.instance.organizacao_id = fluxo.organizacao_id

    def irmaos(self):
        return self.fluxo.campos.all()

    def clean(self):
        dados = super().clean()
        if dados.get("somar") and dados.get("tipo") not in (None, Campo.Tipo.NUMERO):
            self.add_error("somar", _("Só dá para somar um campo de número."))
        return dados

    @property
    def onde(self):
        """The field that says where the value shows, for the page shared with the contacts' fields."""
        return self["no_quadro"]


OpcoesFormSet = formset_de_opcoes(Campo, Opcao)
