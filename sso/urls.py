from django.urls import path

from . import views

urlpatterns = [
    path("", views.configurar, name="configurar"),
    path("conta/", views.salvar_conta, name="salvar_conta"),
    path("conta/apagar/", views.apagar_conta, name="apagar_conta"),
    path("opcoes/", views.salvar_opcoes, name="salvar_opcoes"),
    path("testar/", views.testar, name="testar"),
    path("dominios/", views.adicionar_dominio, name="adicionar_dominio"),
    path("dominios/<int:pk>/", views.dominio, name="dominio"),
    path("entrar/", views.entrar, name="entrar"),
    path("retorno/", views.retorno, name="retorno"),
    path("saml/", views.retorno_saml, name="retorno_saml"),
    path("saml/metadados/", views.metadados, name="metadados"),
]
