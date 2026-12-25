from django.urls import path

from . import views

urlpatterns = [path("", views.pelo_email, name="pelo_email")]
