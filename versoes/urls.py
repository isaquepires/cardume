from django.urls import path

from . import views

urlpatterns = [
    path("cards/<int:numero>/", views.historico, name="historico"),
    path("<int:pk>/restaurar/", views.restaurar, name="restaurar"),
]
