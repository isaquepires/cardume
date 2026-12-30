from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("usar/<str:chave>/", views.usar, name="usar"),
    path("fluxos/<int:fluxo>/salvar/", views.salvar, name="salvar"),
    path("<int:pk>/apagar/", views.apagar, name="apagar"),
    path("grupos/", views.grupos_prontos, name="grupos"),
    path("grupos/novo/", views.grupo_pronto, name="novo_grupo"),
    path("grupos/<int:pk>/", views.grupo_pronto, name="grupo"),
    path("grupos/do-card/<int:grupo>/", views.guardar_grupo, name="guardar_grupo"),
    path("grupos/no-card/<int:numero>/", views.usar_grupo, name="usar_grupo"),
    path("kits/", views.kits, name="kits"),
    path("kits/<str:chave>/", views.aplicar, name="aplicar"),
]
