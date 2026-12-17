from django.urls import path

from . import views

urlpatterns = [
    path("fluxos/<int:fluxo>/", views.fluxo, name="fluxo"),
    path("cards/<int:numero>/datas/", views.datas, name="datas"),
]
