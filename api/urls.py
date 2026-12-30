from django.urls import path

from . import v1, views

urlpatterns = [
    path("", views.chaves, name="chaves"),
    path("chaves/<int:pk>/revogar/", views.revogar, name="revogar"),
    # the API's addresses end with "/", like the pages'
    path("v1/", v1.inicio, name="inicio"),
    path("v1/fluxos/", v1.fluxos, name="fluxos"),
    path("v1/fluxos/<int:pk>/", v1.fluxo, name="fluxo"),
    path("v1/cards/", v1.cards, name="cards"),
    path("v1/cards/<int:numero>/", v1.card, name="card"),
    path("v1/cards/<int:numero>/mover/", v1.mover, name="mover"),
    path("v1/cards/<int:numero>/duplicar/", v1.duplicar, name="duplicar"),
    path("v1/cards/<int:numero>/comentarios/", v1.comentarios, name="comentarios"),
    path("v1/cards/<int:numero>/comentarios/<int:pk>/", v1.comentario, name="comentario"),
    path("v1/cards/<int:numero>/tarefas/", v1.tarefas_do_card, name="tarefas_do_card"),
    path("v1/tarefas/", v1.tarefas, name="tarefas"),
    path("v1/tarefas/<int:pk>/", v1.tarefa, name="tarefa"),
    path("v1/tarefas/<int:pk>/virar-card/", v1.virar_card, name="virar_card"),
    path("v1/tags/", v1.tags, name="tags"),
    path("v1/pessoas/", v1.pessoas, name="pessoas"),
]
