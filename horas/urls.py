from django.urls import path

from . import views

urlpatterns = [
    path("", views.folha, name="folha"),
    path("equipe/", views.equipe, name="equipe"),
    path("equipe/horas.csv", views.planilha, name="planilha"),
    path("equipe/horas.xlsx", views.planilha, {"formato": "xlsx"}, name="planilha_excel"),
    path("cards/<int:numero>/", views.card, name="card"),
    path("cards/<int:numero>/previstas/", views.previstas, name="previstas"),
    path("cards/<int:numero>/cronometro/", views.iniciar, name="iniciar"),
    path("cronometro/", views.cronometro, name="cronometro"),
    path("<int:pk>/", views.registro, name="registro"),
]
