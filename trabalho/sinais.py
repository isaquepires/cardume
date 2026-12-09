"""Sinais de domínio, disparados pelos serviços só depois do commit da transação.

As automações, os webhooks e as notificações das próximas fases escutam estes sinais em vez de tocar nas telas.
Todos levam `autor` (quem fez a ação, ou None quando foi o sistema).
"""

from django.dispatch import Signal

# card
card_criado = Signal()
# card, vinculo, de_coluna (None quando o card acabou de entrar no fluxo)
card_entrou_na_coluna = Signal()
# card, fluxo, de_coluna
card_saiu_do_fluxo = Signal()
# card, de, para
status_alterado = Signal()
# tarefa
tarefa_concluida = Signal()
