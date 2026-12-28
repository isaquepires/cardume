from django.apps import AppConfig
from django.db.backends.signals import connection_created


class TrabalhoConfig(AppConfig):
    name = 'trabalho'

    def ready(self):
        connection_created.connect(sem_jit, dispatch_uid="trabalho.sem_jit")


def sem_jit(connection, **_extra):
    """Turns off PostgreSQL's just-in-time compilation. In an organization with thousands of cards, the condition that
    says which ones a person sees looks costly enough to PostgreSQL for it to compile the query first, which takes ten
    times longer than running it."""
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SET jit = off")
