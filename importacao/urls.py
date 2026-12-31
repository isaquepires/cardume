from django.urls import path

from . import views

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("de/<slug:codigo>/", views.inicio_de_outro, name="de_outro"),
    path("<int:pk>/", views.importacao, name="importacao"),
    path("<int:pk>/descartar/", views.descartar, name="descartar"),
    path("<int:pk>/desfazer/", views.desfazer, name="desfazer"),
]
