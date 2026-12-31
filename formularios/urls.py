from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("novo/", views.formulario, name="novo"),
    path("<int:pk>/", views.formulario, name="formulario"),
    path("<int:pk>/respostas.<str:formato>", views.exportar, name="exportar"),
    path("respostas/<int:pk>/apagar/", views.apagar_resposta, name="apagar_resposta"),
    path("r/<str:chave>/", views.responder, name="responder"),
]
