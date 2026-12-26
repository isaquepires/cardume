from django.urls import path

from . import views_do_portal as views

urlpatterns = [
    path("", views.raiz, name="raiz"),
    path("<slug:slug>/", views.inicio, name="inicio"),
    path("<slug:slug>/entrar/", views.entrar, name="entrar"),
    path("<slug:slug>/entrar/<str:chave>/", views.entrada, name="entrada"),
    path("<slug:slug>/sair/", views.sair, name="sair"),
    path("<slug:slug>/pedido/", views.pedido, name="pedido"),
    path("<slug:slug>/avisos/", views.escolher_avisos, name="escolher_avisos"),
    path("<slug:slug>/avisos/<str:assinado>/", views.avisos, name="avisos"),
    path("<slug:slug>/logo/<int:versao>/", views.logo, name="logo"),
    path("<slug:slug>/<int:numero>/", views.assunto, name="assunto"),
    path("<slug:slug>/<int:numero>/arquivos/<int:pk>/", views.arquivo, name="arquivo"),
]
