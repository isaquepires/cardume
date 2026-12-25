"""Signals about accounts, for the modules to listen to."""

from django.dispatch import Signal

# The account went to the person its email belongs to, after someone else may have been using it: whatever gives access
# without a password (API keys, secret addresses) must stop working. Carries `usuario`.
conta_retomada = Signal()
