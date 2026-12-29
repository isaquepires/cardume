from django.urls import path

from . import views

urlpatterns = [
    path("", views.central, name="central"),
    path("lidas/", views.marcar_como_lidas, name="marcar_como_lidas"),
    path("nao-lidas/", views.nao_lidas, name="nao_lidas"),
    path("preferencias/", views.preferencias, name="preferencias"),
    path("<int:pk>/", views.abrir, name="abrir"),
]
