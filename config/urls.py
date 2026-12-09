from django.contrib import admin
from django.urls import include, path

from organizacoes import views as organizacoes

urlpatterns = [
    path("", organizacoes.inicio, name="inicio"),
    path("organizacoes/nova/", organizacoes.nova_organizacao, name="nova_organizacao"),
    path("o/<slug:slug>/membros/", organizacoes.membros, name="membros"),
    path("o/<slug:slug>/membros/<int:pk>/", organizacoes.alterar_membro, name="alterar_membro"),
    path("o/<slug:slug>/", include("trabalho.urls")),
    path("contas/", include("allauth.urls")),
    path("idioma/", include("django.conf.urls.i18n")),
    path("admin/", admin.site.urls),
]
