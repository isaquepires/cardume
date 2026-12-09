from django.urls import path

from . import views

urlpatterns = [
    path("fluxos/<int:fluxo>/", views.fluxo, name="fluxo"),
    path("fluxos/<int:fluxo>/nova/", views.automacao, name="nova"),
    path("<int:pk>/", views.automacao, name="automacao"),
]
