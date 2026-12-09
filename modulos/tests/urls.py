"""The project's routes plus those of the modules installed while a test runs (config/urls.py reads them once)."""

from config.urls import urlpatterns as do_projeto
from modulos.rotas import rotas_dos_modulos

urlpatterns = [*do_projeto, *rotas_dos_modulos()]
