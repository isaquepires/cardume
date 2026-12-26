from django.urls import path

from . import views

urlpatterns = [
    path("", views.configurar, name="configurar"),
    path("card/<int:numero>/", views.card, name="card"),
    path("card/<int:numero>/tirar/", views.tirar, name="tirar"),
    path("recados/<int:pk>/apagar/", views.apagar_recado, name="apagar_recado"),
    path("contatos/<int:pk>/dar/", views.dar_acesso, name="dar_acesso"),
    path("contatos/<int:pk>/tirar/", views.tirar_acesso, name="tirar_acesso"),
]
