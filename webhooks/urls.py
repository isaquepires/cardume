from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("novo/", views.novo, name="novo"),
    path("<int:pk>/", views.webhook, name="webhook"),
    path("<int:pk>/acao/", views.acao, name="acao"),
    path("entregas/<int:pk>/reenviar/", views.reenviar, name="reenviar"),
]
