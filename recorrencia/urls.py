from django.urls import path

from . import views

urlpatterns = [path("tarefas/<int:pk>/", views.tarefa, name="tarefa")]
