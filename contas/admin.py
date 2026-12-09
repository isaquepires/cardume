from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.translation import gettext_lazy as _

from .models import Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    ordering = ["email"]
    list_display = ["email", "nome", "is_active", "is_staff", "date_joined"]
    search_fields = ["email", "nome"]
    fieldsets = [
        (None, {"fields": ["email", "password"]}),
        (_("Dados"), {"fields": ["nome"]}),
        (_("Permissões"), {"fields": ["is_active", "is_staff", "is_superuser", "groups", "user_permissions"]}),
        (_("Datas"), {"fields": ["last_login", "date_joined"]}),
    ]
    add_fieldsets = [(None, {"classes": ["wide"], "fields": ["email", "nome", "password1", "password2"]})]
