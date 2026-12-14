from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("enviar/", views.enviar, name="enviar"),
    path("<int:pk>/", views.baixar, name="baixar"),
    path("<int:pk>/apagar/", views.apagar, name="apagar"),
]
