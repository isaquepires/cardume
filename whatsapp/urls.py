from django.urls import path

from . import views

urlpatterns = [
    path("", views.configurar, name="configurar"),
    path("conectar/", views.conectar, name="conectar"),
    path("modelos/", views.atualizar_modelos, name="atualizar_modelos"),
    path("desconectar/", views.desconectar, name="desconectar"),
    path("card/<int:numero>/", views.conversa, name="conversa"),
]
