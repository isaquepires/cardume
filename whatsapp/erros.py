"""Meta's error codes, in words that say what people can do."""

from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

TOKEN_RECUSADO = {0, 190}
FORA_DA_JANELA = 131047

# what people can do about each refusal; for the others, Meta's own message is shown
EXPLICACOES = {
    **dict.fromkeys(TOKEN_RECUSADO, gettext_noop("O token de acesso venceu ou foi revogado. Um administrador precisa pôr outro na configuração do WhatsApp.")),
    **dict.fromkeys(
        (3, 10, 131005, *range(200, 300)),
        gettext_noop("O token de acesso não tem permissão para isto. Confira as permissões e as contas do usuário do sistema na Meta."),
    ),
    **dict.fromkeys(
        (4, 80007, 130429, 131056), gettext_noop("O WhatsApp pediu para mandar mais devagar. Tente de novo em alguns minutos.")
    ),
    **dict.fromkeys((1, 2, 131000, 131016), gettext_noop("O WhatsApp está com um problema agora. Tente de novo em alguns minutos.")),
    FORA_DA_JANELA: gettext_noop("Faz mais de 24 horas que a pessoa escreveu. Agora só dá para mandar um modelo aprovado."),
    130403: gettext_noop("A pessoa bloqueou as mensagens da empresa."),
    131021: gettext_noop("Este é o número da própria empresa."),
    131026: gettext_noop("A mensagem não pode chegar a este número: ele pode não ter WhatsApp ou usar uma versão antiga do aplicativo."),
    131030: gettext_noop("O número de teste da Meta só escreve para quem está na lista de destinatários dele. Ponha este número na lista, na página do app."),
    131049: gettext_noop("O WhatsApp não entregou, para a pessoa não receber mensagens de marketing demais. Tente outro dia."),
    131050: gettext_noop("A pessoa pediu para não receber mensagens de marketing da empresa."),
    **dict.fromkeys(
        (132000, 132001, 132012, 132015, 132016),
        gettext_noop("O WhatsApp não aceitou este modelo: ele mudou, está pausado ou não está aprovado neste idioma. Atualize a lista de modelos na configuração."),
    ),
}


def explicar(codigo, detalhe=""):
    """What to tell people about an error code, with Meta's own message when Cardume has nothing better to say."""
    if codigo in EXPLICACOES:
        return _(EXPLICACOES[codigo])
    return _("O WhatsApp recusou: %(detalhe)s (código %(codigo)s).") % {"detalhe": detalhe or "—", "codigo": codigo}
