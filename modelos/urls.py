from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("usar/<str:chave>/", views.usar, name="usar"),
    path("fluxos/<int:fluxo>/salvar/", views.salvar, name="salvar"),
    path("<int:pk>/apagar/", views.apagar, name="apagar"),
    path("kits/", views.kits, name="kits"),
    path("kits/<str:chave>/", views.aplicar, name="aplicar"),
]
