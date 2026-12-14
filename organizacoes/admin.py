from django import forms
from django.contrib import admin
from django.db.models import Count
from django.utils.translation import gettext_lazy as _

from modulos.registro import instalados

from .models import Membro, Organizacao, Plano, RegistroDeAuditoria


def _modulos_instalados():
    return [(modulo.codigo, modulo.titulo) for modulo in instalados()]


class PlanoForm(forms.ModelForm):
    modulos = forms.MultipleChoiceField(
        label=_("Módulos"),
        required=False,
        choices=_modulos_instalados,
        widget=forms.CheckboxSelectMultiple,
        help_text=_("Os módulos instalados (variável MODULOS) que as organizações deste plano podem ligar."),
    )

    class Meta:
        model = Plano
        fields = ["nome", "modulos", "cota_de_arquivos_mb", "padrao"]

    def clean_modulos(self):
        # a module taken out of MODULOS stays in the plan, for when it comes back
        instalados_ = {codigo for codigo, _titulo in _modulos_instalados()}
        guardados = [codigo for codigo in self.instance.modulos if codigo not in instalados_]
        return [*self.cleaned_data["modulos"], *guardados]


@admin.register(Plano)
class PlanoAdmin(admin.ModelAdmin):
    form = PlanoForm
    list_display = ["nome", "padrao", "lista_de_modulos", "cota_de_arquivos_mb", "organizacoes"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(quantas_organizacoes=Count("organizacoes"))

    @admin.display(description=_("módulos"))
    def lista_de_modulos(self, plano):
        return ", ".join(titulo for codigo, titulo in _modulos_instalados() if codigo in plano.modulos) or "—"

    @admin.display(description=_("organizações"), ordering="quantas_organizacoes")
    def organizacoes(self, plano):
        return plano.quantas_organizacoes


class MembroInline(admin.TabularInline):
    model = Membro
    extra = 0
    autocomplete_fields = ["usuario"]


@admin.register(Organizacao)
class OrganizacaoAdmin(admin.ModelAdmin):
    list_display = ["nome", "slug", "plano", "dominio", "criada_em"]
    list_filter = ["plano"]
    search_fields = ["nome", "slug", "dominio"]
    inlines = [MembroInline]


@admin.register(RegistroDeAuditoria)
class RegistroDeAuditoriaAdmin(admin.ModelAdmin):
    """Read-only: the log is written by the services, never by hand."""

    list_display = ["quando", "organizacao", "acao", "autor", "pessoa"]
    list_filter = ["acao"]
    list_select_related = ["organizacao", "autor", "pessoa"]
    search_fields = ["organizacao__nome"]
    date_hierarchy = "quando"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
