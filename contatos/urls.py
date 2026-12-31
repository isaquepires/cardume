from django.urls import path

from . import views

urlpatterns = [
    path("", views.lista, name="lista"),
    path("novo/", views.contato, name="novo"),
    path("<int:pk>/", views.contato, name="contato"),
    path("<int:pk>/apagar/", views.apagar, name="apagar"),
    path("<int:pk>/exportar/", views.exportar, name="exportar"),
    path("grupos/", views.grupos, name="grupos"),
    path("campos/", views.campos, name="campos"),
    path("campos/novo/", views.campo, name="novo_campo"),
    path("campos/<int:pk>/", views.campo, name="campo"),
    path("cards/<int:numero>/", views.do_card, name="do_card"),
    path("cards/<int:numero>/procurar/", views.procurar, name="procurar"),
    path("cards/<int:numero>/emails/", views.emails, name="emails"),
]
