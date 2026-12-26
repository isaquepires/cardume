from django.urls import path

from . import views

urlpatterns = [path("<str:chave>/", views.avisos, name="avisos")]
