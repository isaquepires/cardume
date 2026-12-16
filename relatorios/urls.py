from django.urls import path

from . import views

urlpatterns = [
    path("fluxos/<int:fluxo>/", views.fluxo, name="fluxo"),
    path("fluxos/<int:fluxo>/cards.csv", views.planilha, name="planilha"),
]
