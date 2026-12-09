from django.urls import path

from . import views

app_name = "contas"

urlpatterns = [
    path("", views.conta, name="conta"),
    path("meus-dados.json", views.exportar, name="exportar"),
    path("apagar/", views.apagar, name="apagar"),
]
