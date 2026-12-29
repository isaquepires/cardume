from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_noop

from modulos import Aviso, Modulo, Permissao


class WhatsappConfig(AppConfig):
    name = "whatsapp"
    verbose_name = _("WhatsApp")
    modulo = Modulo(
        codigo="whatsapp",
        titulo=_("WhatsApp"),
        descricao=_(
            "O número da empresa na plataforma oficial da Meta: cada conversa nova vira um card, e a equipe responde "
            "pela página dele. Precisa de um app na Meta, que cobra pelas mensagens."
        ),
        ligado_por_padrao=False,
        requer=("atendimento", "arquivos"),
        paineis={
            "card": "whatsapp/painel_do_card.html",
            "apagar_card": "whatsapp/ao_apagar_o_card.html",
            "contato": "whatsapp/painel_do_contato.html",
            "atendimento": "whatsapp/painel_do_atendimento.html",
            "configuracoes": "whatsapp/painel_das_configuracoes.html",
        },
        urls="whatsapp.urls",
        urls_gerais="whatsapp.urls_gerais",
        permissoes=(
            Permissao("whatsapp.ver", _("Ver as conversas do WhatsApp")),
            Permissao("whatsapp.enviar", _("Escrever no WhatsApp pelos cards")),
        ),
        periodicas=("whatsapp.servicos.rodada",),
        avisos=(
            Aviso(
                "whatsapp.mensagem",
                _("Quando chega uma mensagem do WhatsApp num card de que participo"),
                gettext_noop("%(remetente)s escreveu no WhatsApp, no card #%(numero)s “%(card)s”."),
            ),
            Aviso(
                "whatsapp.falha",
                _("Quando uma mensagem minha no WhatsApp não chega"),
                gettext_noop("Sua mensagem para %(contato)s no WhatsApp, no card #%(numero)s “%(card)s”, não chegou. %(motivo)s"),
                valores="whatsapp.servicos.valores_da_falha",
            ),
        ),
        dados_pessoais="whatsapp.servicos.dados_pessoais",
    )

    def ready(self):
        from contatos import sinais
        from organizacoes import auditoria

        from . import servicos

        sinais.dados_do_contato.connect(servicos.dados_do_contato, dispatch_uid="whatsapp.dados_do_contato")
        auditoria.registrar_acoes(
            {
                "whatsapp_conectado": (_("WhatsApp conectado"), _("conectou o número %(numero)s do WhatsApp")),
                "whatsapp_configurado": (_("WhatsApp configurado"), _("mudou para onde vão as conversas do WhatsApp")),
                "whatsapp_desconectado": (_("WhatsApp desconectado"), _("desconectou o número %(numero)s do WhatsApp")),
            }
        )
