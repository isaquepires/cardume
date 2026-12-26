from django.urls import path

from . import views

urlpatterns = [
    path("", views.instalar, name="instalar"),
    path("configurar/", views.configurar, name="configurar"),
]
