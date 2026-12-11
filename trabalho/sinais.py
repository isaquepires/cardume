"""Domain signals, fired by the services only after the transaction commits.

The automations, webhooks and notifications of the next phases listen to these signals instead of touching the pages.
All of them carry `autor` (who performed the action, or None when it was the system).
"""

from django.dispatch import Signal

# card
card_criado = Signal()
# card, campos (the names of the fields that changed), antes ({field: old value} for the single-value fields)
card_editado = Signal()
# card, vinculo, de_coluna (None when the card has just entered the flow)
card_entrou_na_coluna = Signal()
# card, fluxo, de_coluna
card_saiu_do_fluxo = Signal()
# card, de (from), para (to)
status_alterado = Signal()
# tarefa (task)
tarefa_concluida = Signal()
