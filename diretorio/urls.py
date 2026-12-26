from django.urls import path, re_path

from . import scim, views

# directories join "/Users" to the address they are given, without a "/" at the end; one that sends it is taken too
urlpatterns = [
    path("", views.configurar, name="configurar"),
    path("chave/", views.gerar_chave, name="gerar_chave"),
    path("opcoes/", views.salvar_opcoes, name="salvar_opcoes"),
    path("desligar/", views.desligar, name="desligar"),
    re_path(r"^scim/v2/Users/?$", scim.pessoas, name="pessoas"),
    re_path(r"^scim/v2/Users/(?P<pk>[^/.][^/]*)/?$", scim.pessoa, name="pessoa"),
    re_path(r"^scim/v2/Groups/?$", scim.grupos, name="grupos"),
    re_path(r"^scim/v2/Groups/(?P<pk>[^/.][^/]*)/?$", scim.grupo, name="grupo"),
    re_path(r"^scim/v2/ServiceProviderConfig/?$", scim.configuracao, name="configuracao"),
    re_path(r"^scim/v2/ResourceTypes/?$", scim.tipos, name="tipos"),
    re_path(r"^scim/v2/ResourceTypes/(?P<um>[^/]+)/?$", scim.tipos, name="tipo"),
    re_path(r"^scim/v2/Schemas/?$", scim.descricoes, name="esquemas"),
    re_path(r"^scim/v2/Schemas/(?P<um>[^/]+)/?$", scim.descricoes, name="esquema"),
    re_path(r"^scim/v2(?P<resto>/.*)?$", scim.desconhecido, name="scim"),
]
