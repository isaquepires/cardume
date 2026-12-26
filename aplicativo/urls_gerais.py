from django.urls import path

from . import views

urlpatterns = [
    path("trabalhador.js", views.trabalhador, name="trabalhador"),
    path("sem-conexao/", views.sem_conexao, name="sem_conexao"),
    path("<str:chave>/manifesto.webmanifest", views.manifesto, name="manifesto"),
    path("<str:chave>/<str:versao>/icone-<int:lado>.png", views.icone, name="icone"),
    path("<str:chave>/<str:versao>/icone-com-margem-<int:lado>.png", views.icone, {"mascara": True}, name="icone_com_margem"),
]
