from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _

from modulos import Modulo


class NotificacoesConfig(AppConfig):
    name = "notificacoes"
    verbose_name = _("Notificações")
    modulo = Modulo(
        codigo="notificacoes",
        titulo=_("Notificações"),
        descricao=_(
            "Avisa, no sino do topo e por e-mail, quando alguém dá uma tarefa para a pessoa, a inclui num card, a "
            "chama com @ ou comenta nos cards de que ela participa. O que acontece perto vem junto num e-mail só, e "
            "cada pessoa escolhe o que recebe em cada lugar."
        ),
        paineis={"topo": "notificacoes/sino.html", "menu_da_conta": "notificacoes/menu.html"},
        urls="notificacoes.urls",
        periodicas=("notificacoes.servicos.enviar_pendentes", "notificacoes.servicos.limpar_antigas"),
        dados_pessoais="notificacoes.servicos.dados_pessoais",
    )

    def ready(self):
        from trabalho import sinais

        from . import servicos

        sinais.tarefa_criada.connect(servicos.tarefa_criada, dispatch_uid="notificacoes.tarefa_criada")
        sinais.tarefa_editada.connect(servicos.tarefa_editada, dispatch_uid="notificacoes.tarefa_editada")
        sinais.card_editado.connect(servicos.card_editado, dispatch_uid="notificacoes.card_editado")
        sinais.card_comentado.connect(servicos.card_comentado, dispatch_uid="notificacoes.card_comentado")
        sinais.comentario_editado.connect(servicos.comentario_editado, dispatch_uid="notificacoes.comentario_editado")
        sinais.card_entrou_na_coluna.connect(servicos.card_entrou_na_coluna, dispatch_uid="notificacoes.coluna")
        sinais.status_alterado.connect(servicos.status_alterado, dispatch_uid="notificacoes.status")
        sinais.aviso.connect(servicos.aviso, dispatch_uid="notificacoes.aviso")
