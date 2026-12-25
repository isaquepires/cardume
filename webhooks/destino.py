"""Where a webhook may point (see modulos/rede.py): public addresses over HTTPS, and the internal network too when the
installation sets WEBHOOKS_REDE_INTERNA."""

from modulos.rede import DestinoRecusado, Saida

__all__ = ["DestinoRecusado", "saida", "verificar"]

saida = Saida("WEBHOOKS_REDE_INTERNA")
verificar = saida.verificar
