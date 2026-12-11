from django.urls import path

from . import views

urlpatterns = [
    path("fluxos/<int:fluxo>/", views.fluxo, name="fluxo"),
    path("fluxos/<int:fluxo>/novo/", views.campo, name="novo"),
    path("<int:pk>/", views.campo, name="campo"),
    path("cards/<int:numero>/fluxos/<int:fluxo>/", views.valores, name="valores"),
]
