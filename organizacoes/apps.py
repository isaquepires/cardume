from django.apps import AppConfig


class OrganizacoesConfig(AppConfig):
    name = "organizacoes"

    def ready(self):
        from . import checks  # noqa: F401  (registers the system checks)
