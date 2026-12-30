from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("enviar/", views.enviar, name="enviar"),
    path("<int:pk>/", views.baixar, name="baixar"),
    path("<int:pk>/capa.webp", views.capa, name="capa"),
    path("<int:pk>/usar-na-capa/", views.usar_na_capa, name="usar_na_capa"),
    path("<int:pk>/apagar/", views.apagar, name="apagar"),
]
