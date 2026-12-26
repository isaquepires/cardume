from django.apps import AppConfig


class ContasConfig(AppConfig):
    name = 'contas'

    def ready(self):
        from allauth.account.signals import email_confirmed

        from . import servicos

        email_confirmed.connect(servicos.ao_confirmar_email, dispatch_uid="contas_email_confirmado")
