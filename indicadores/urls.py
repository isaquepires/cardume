from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("novo/", views.novo, name="novo"),
    path("<int:pk>/", views.painel, name="painel"),
    path("<int:pk>/editar/", views.editar, name="editar"),
    path("<int:pk>/apagar/", views.apagar, name="apagar"),
    path("<int:pk>/indicadores/", views.novo_indicador, name="novo_indicador"),
    path("indicadores/<int:pk>/", views.indicador, name="indicador"),
    path("indicadores/<int:pk>/apagar/", views.apagar_indicador, name="apagar_indicador"),
    path("indicadores/<int:pk>/mover/", views.mover_indicador, name="mover_indicador"),
]
