from django.apps import AppConfig


class ModulosConfig(AppConfig):
    name = "modulos"

    def ready(self):
        from . import checks  # noqa: F401  (registers the system checks)
