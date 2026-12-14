"""The contacts module's own signals, for modules that build on it (`Modulo.requer`)."""

from django.dispatch import Signal

# Sent before a card's email goes out, with card and por (the sender). A receiver may answer with the address replies
# should go to (the service inbox's); without one, replies go to the sender.
endereco_de_resposta = Signal()
