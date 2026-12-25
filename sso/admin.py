from django.contrib import admin

from .models import Dominio


@admin.register(Dominio)
class DominioAdmin(admin.ModelAdmin):
    """Whoever runs the installation may confirm a domain the DNS cannot, such as an internal one."""

    list_display = ["nome", "organizacao", "confirmado_em"]
    list_filter = ["confirmado_em"]
    search_fields = ["nome", "organizacao__nome"]
    autocomplete_fields = ["organizacao"]
    readonly_fields = ["criado_em"]
