"""Signals about company sign-in, for the modules to listen to."""

from django.dispatch import Signal

# Someone who came in with the company's account is about to join the organization without an invitation. Carries
# `conta` (the ContaDaEmpresa) and `usuario`; a receiver that knows better raises identidade.EntradaRecusada.
entrada_sem_convite = Signal()
