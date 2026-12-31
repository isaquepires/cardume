from django.urls import path

from . import views

app_name = "trabalho"

urlpatterns = [
    path("", views.painel, name="painel"),
    path("fluxos/", views.fluxos, name="fluxos"),
    path("fluxos/novo/", views.novo_fluxo, name="novo_fluxo"),
    path("fluxos/<int:pk>/", views.quadro, name="quadro"),
    path("fluxos/<int:pk>/lista/", views.lista, name="lista"),
    path("fluxos/<int:pk>/lista/cards.csv", views.planilha_da_lista, name="planilha_da_lista"),
    path("fluxos/<int:pk>/lista/cards.xlsx", views.planilha_da_lista, {"formato": "xlsx"}, name="planilha_da_lista_excel"),
    path("fluxos/<int:pk>/lote/", views.lote, name="lote"),
    path("fluxos/<int:pk>/favorito/", views.favoritar_fluxo, name="favoritar_fluxo"),
    path("fluxos/<int:pk>/configurar/", views.configurar_fluxo, name="configurar_fluxo"),
    path("fluxos/<int:pk>/colunas/<int:coluna_pk>/novo-card/", views.novo_card, name="novo_card"),
    path("vinculos/<int:pk>/mover/", views.mover, name="mover"),
    path("vinculos/<int:pk>/desvincular/", views.desvincular, name="desvincular"),
    path("busca/", views.busca, name="busca"),
    path("cards/", views.cards, name="cards"),
    path("filtros/salvar/", views.salvar_filtro, name="salvar_filtro"),
    path("filtros/<int:pk>/apagar/", views.apagar_filtro, name="apagar_filtro"),
    path("c/<int:numero>/", views.card, name="card"),
    path("c/<int:numero>/editar/", views.editar_card, name="editar_card"),
    path("c/<int:numero>/duplicar/", views.duplicar_card, name="duplicar_card"),
    path("c/<int:numero>/apagar/", views.apagar_card, name="apagar_card"),
    path("c/<int:numero>/status/", views.alterar_status, name="alterar_status"),
    path("c/<int:numero>/comentar/", views.comentar, name="comentar"),
    path("c/<int:numero>/vincular/", views.vincular, name="vincular"),
    path("c/<int:numero>/novo-filho/", views.novo_filho, name="novo_filho"),
    path("c/<int:numero>/nova-tarefa/", views.nova_tarefa, name="nova_tarefa"),
    path("c/<int:numero>/novo-grupo/", views.novo_grupo, name="novo_grupo"),
    path("comentarios/<int:pk>/", views.comentario, name="comentario"),
    path("grupos/<int:pk>/", views.grupo, name="grupo"),
    path("tarefas/", views.tarefas, name="tarefas"),
    path("tarefas/lote/", views.lote_de_tarefas, name="lote_de_tarefas"),
    path("tarefas/<int:pk>/", views.tarefa, name="tarefa"),
    path("tarefas/<int:pk>/virar-card/", views.transformar_em_card, name="transformar_em_card"),
    path("tarefas/<int:pk>/alternar/", views.alternar_tarefa, name="alternar_tarefa"),
    path("tags/", views.tags, name="tags"),
    path("tags/<int:pk>/apagar/", views.apagar_tag, name="apagar_tag"),
]
