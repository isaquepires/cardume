"""Domain signals, fired by the services only after the transaction commits.

The automations, the notifications, the webhooks and the other modules listen to these signals instead of touching the
pages. All of them carry `autor` (who performed the action, or None when it was the system).
"""

from django.dispatch import Signal

# card
card_criado = Signal()
# card. Unlike the others, sent inside the transaction, right before the card goes: receivers can still read it and
# everything about it, and what they write is undone if the deletion is
card_sera_apagado = Signal()
# card, campos (the names of the fields that changed), antes ({field: old value}; for the many-valued fields, such
# as equipe and tags, the set of the old ids)
card_editado = Signal()
# card, comentario (the timeline Evento holding the comment)
# also mencionados, the users named in it with an @
card_comentado = Signal()
# card, comentario, mencionados (the users its new text names and the old one did not), autor
comentario_editado = Signal()
# card, vinculo, de_coluna (None when the card has just entered the flow)
card_entrou_na_coluna = Signal()
# card, fluxo, de_coluna
card_saiu_do_fluxo = Signal()
# card, de (from), para (to)
status_alterado = Signal()
# tarefa (task), private ones included: each receiver decides who may hear of it
tarefa_criada = Signal()
# tarefa (task)
tarefa_concluida = Signal()
# tarefa, campos (the names of the fields that changed), antes ({field: old value})
tarefa_editada = Signal()
# tarefa: the deleted task as it was, with its old pk, for whoever tells others about it
tarefa_apagada = Signal()

# fluxos (their ids): many cards created at once (servicos.criar_cards_em_lote), which send none of the signals above.
# Only for keeping what is on the screen up to date: it must not set off automations, webhooks or emails
cards_em_lote = Signal()

# A module asks that people be told about something of its own (a calendar event they were added to...), without
# knowing who tells them: the notifications module listens, when it is on. Carries organizacao, destinatarios (the
# people), tipo (one of the module's Modulo.avisos codes), caminho (the page's path), permissao (the one that page asks
# for, if any: those without it are left out), card (or None) and dados (the values the aviso's sentence names, ready
# for JSON). Send it after the commit.
aviso = Signal()
