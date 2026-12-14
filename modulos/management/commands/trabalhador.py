"""The platform's worker: runs the core's periodic work (clearing expired invitations) and the modules'
(Modulo.periodicas), such as delayed automations, every round. Run one per installation, beside the web server; with Docker Compose it is the `trabalhador` service."""

import logging
import signal
import threading

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils.module_loading import import_string

from modulos.registro import instalados

logger = logging.getLogger("cardume.trabalhador")


# the core's own periodic work, run before the modules'
DO_NUCLEO = ("organizacoes.servicos.limpar_convites_vencidos",)


def periodicas():
    nucleo = [("nucleo", caminho, import_string(caminho)) for caminho in DO_NUCLEO]
    return nucleo + [
        (modulo.codigo, caminho, import_string(caminho)) for modulo in instalados() for caminho in modulo.periodicas
    ]


def uma_rodada(tarefas):
    """Calls each function once. A failure is logged and does not stop the others."""
    for codigo, caminho, funcao in tarefas:
        try:
            funcao()
        except Exception:
            logger.exception("[ERROR] %s (module %s) failed", caminho, codigo)


class Command(BaseCommand):
    help = "Runs the modules' periodic work (delayed automations and the like) every few seconds."

    def add_arguments(self, parser):
        parser.add_argument("--intervalo", type=int, default=30, help="Seconds between rounds (default 30).")
        parser.add_argument("--uma-vez", action="store_true", help="Run a single round and exit.")

    def handle(self, *args, intervalo, uma_vez, **options):
        tarefas = periodicas()
        if uma_vez:
            uma_rodada(tarefas)
            return
        parar = threading.Event()
        for sinal in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sinal, lambda *_args: parar.set())
        nomes = ", ".join(caminho for _codigo, caminho, _funcao in tarefas) or "nothing"
        self.stdout.write(f"Worker running every {intervalo}s: {nomes}.")
        while not parar.is_set():
            # a long-running process drops connections the database closed or that grew too old
            close_old_connections()
            uma_rodada(tarefas)
            parar.wait(intervalo)
        self.stdout.write("Worker stopped.")
