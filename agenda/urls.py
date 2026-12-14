from django.urls import path

from . import views

urlpatterns = [
    path("", views.mes, name="mes"),
    path("novo/", views.compromisso, name="novo"),
    path("<int:pk>/", views.compromisso, name="compromisso"),
    path("assinar/", views.assinar, name="assinar"),
    path("ics/<str:chave>/", views.ics, name="ics"),
]
