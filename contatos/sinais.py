"""The contacts module's own signals, for modules that build on it (`Modulo.requer`)."""

from django.dispatch import Signal

# Sent before a card's email goes out, with card and por (the sender, None when it is an automation). A receiver may
# answer with the address replies should go to (the service inbox's); without one, replies go to the sender.
endereco_de_resposta = Signal()

# Sent when a contact's data is exported, with contato. A receiver may answer with a dict of what its module keeps about
# the person, which joins the export.
dados_do_contato = Signal()
