from django.contrib import admin
from django.urls import include, path

from modulos.rotas import rotas_dos_modulos
from organizacoes import views as organizacoes
from organizacoes.dominios import dominio_permitido

urlpatterns = [
    path("", organizacoes.inicio, name="inicio"),
    path("organizacoes/nova/", organizacoes.nova_organizacao, name="nova_organizacao"),
    path("dominios/permitido/", dominio_permitido, name="dominio_permitido"),
    path("o/<slug:slug>/membros/", organizacoes.membros, name="membros"),
    path("o/<slug:slug>/membros/<int:pk>/", organizacoes.alterar_membro, name="alterar_membro"),
    path("o/<slug:slug>/convites/<int:pk>/", organizacoes.alterar_convite, name="alterar_convite"),
    path("convite/<str:chave>/", organizacoes.convite, name="convite"),
    path("o/<slug:slug>/equipes/nova/", organizacoes.equipe, name="nova_equipe"),
    path("o/<slug:slug>/equipes/<int:pk>/", organizacoes.equipe, name="equipe"),
    path("o/<slug:slug>/perfis/", organizacoes.perfis, name="perfis"),
    path("o/<slug:slug>/perfis/novo/", organizacoes.perfil, name="novo_perfil"),
    path("o/<slug:slug>/perfis/<int:pk>/", organizacoes.perfil, name="perfil"),
    path("o/<slug:slug>/configuracoes/", organizacoes.configuracoes, name="configuracoes"),
    path("o/<slug:slug>/auditoria/", organizacoes.auditoria_da_organizacao, name="auditoria"),
    path("o/<slug:slug>/configuracoes/logo/<int:versao>/", organizacoes.logo, name="logo"),
    path("o/<slug:slug>/", include("trabalho.urls")),
    # each installed module answers under /o/<slug>/<code>/ (see modulos/)
    *rotas_dos_modulos(),
    path("contas/", include("allauth.urls")),
    path("minha-conta/", include("contas.urls")),
    path("idioma/", include("django.conf.urls.i18n")),
    path("admin/", admin.site.urls),
]
