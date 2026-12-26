from django.urls import path

from . import views

urlpatterns = [path("", views.mudou, name="mudou")]
