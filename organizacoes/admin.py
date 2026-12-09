from django.contrib import admin

from .models import Membro, Organizacao


class MembroInline(admin.TabularInline):
    model = Membro
    extra = 0
    autocomplete_fields = ["usuario"]


@admin.register(Organizacao)
class OrganizacaoAdmin(admin.ModelAdmin):
    list_display = ["nome", "slug", "dominio", "criada_em"]
    search_fields = ["nome", "slug", "dominio"]
    inlines = [MembroInline]
