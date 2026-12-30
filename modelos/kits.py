"""Use kits: one choice that sets an organization up for a kind of work. A kit turns on the modules that work needs
(and, if asked, off the others), creates its tags and creates its flows from the built-in templates, with their
columns, custom fields, automations and color signal limits."""

from dataclasses import dataclass, field

from django.utils.translation import gettext_lazy as _

from trabalho.models import Tag

Cor = Tag.Cor


@dataclass(frozen=True)
class Kit:
    chave: str
    nome: str
    descricao: str
    # the codes of the modules it turns on; flow templates ("modelos") always stay on, since kits live there
    modulos: tuple
    # (built-in template key, flow name)
    fluxos: tuple
    # (tag name, color)
    tags: tuple = ()
    # codes of core features (organizacoes/recursos.py) it turns off when asked to turn off what it does not use
    recursos_desligados: tuple = ()
    # its words for "card" and "flow", by language (see organizacoes/vocabulario.py)
    vocabulario: dict = field(default_factory=dict, hash=False, compare=False)


KITS = [
    Kit(
        "agencia",
        _("Agência de comunicação"),
        _(
            "O comercial e a produção de uma agência: propostas com valor e origem, projetos com entrega combinada e "
            "aprovação do cliente, os clientes nos contatos e num portal onde acompanham o trabalho, pedidos de "
            "orçamento por formulário, a agenda, os arquivos de cada trabalho, as horas de cada pessoa, o cronograma "
            "dos projetos e tarefas que se repetem."
        ),
        (
            "agenda", "aovivo", "aplicativo", "arquivos", "automacoes", "campos", "contatos", "cronograma", "formularios",
            "horas", "importacao", "notificacoes", "portal", "recorrencia", "indicadores", "relatorios",
            "sinalizacao", "versoes",
        ),
        (("vendas", _("Comercial")), ("projetos", _("Produção"))),
        ((_("Cliente novo"), Cor.VERDE), (_("Urgente"), Cor.VERMELHO), (_("Recorrente"), Cor.AZUL)),
    ),
    Kit(
        "atendimento",
        _("Atendimento ao cliente"),
        _(
            "Pedidos e chamados com cliente, canal e urgência, prazos curtos e alertas de quem está esperando; um "
            "chamado resolvido se finaliza sozinho. Os clientes ficam nos contatos, e um formulário, a caixa de "
            "atendimento e o portal do cliente abrem chamados. O tempo gasto em cada chamado fica registrado."
        ),
        (
            "aovivo", "aplicativo", "arquivos", "atendimento", "automacoes", "campos", "contatos", "formularios", "horas",
            "importacao", "indicadores", "notificacoes", "portal", "relatorios", "sinalizacao", "versoes",
        ),
        (("atendimento", _("Atendimento")),),
        ((_("Urgente"), Cor.VERMELHO), (_("Reclamação"), Cor.LARANJA)),
        vocabulario={"pt-br": {"card": "chamado", "cards": "chamados"}, "en": {"card": "ticket", "cards": "tickets"}},
    ),
    Kit(
        "vendas",
        _("Vendas"),
        _(
            "Um funil de vendas com valor e origem, a cobrança das propostas sem retorno, alertas de negócios parados, "
            "os clientes nos contatos, um formulário de pedido de orçamento e a agenda das reuniões."
        ),
        (
            "agenda", "aovivo", "aplicativo", "automacoes", "campos", "contatos", "formularios", "importacao", "notificacoes",
            "recorrencia", "indicadores", "relatorios", "sinalizacao",
        ),
        (("vendas", _("Vendas")),),
        ((_("Cliente novo"), Cor.VERDE), (_("Quente"), Cor.VERMELHO)),
        vocabulario={
            "pt-br": {"card": "negócio", "cards": "negócios", "fluxo": "funil", "fluxos": "funis"},
            "en": {"card": "deal", "cards": "deals", "fluxo": "pipeline", "fluxos": "pipelines"},
        },
    ),
    Kit(
        "conteudo",
        _("Equipe de conteúdo"),
        _(
            "Pauta e produção de conteúdo, com canais, data de publicação, tarefas que se repetem toda semana, a agenda "
            "das gravações, os arquivos de cada peça e o cronograma das publicações."
        ),
        (
            "agenda", "aovivo", "aplicativo", "arquivos", "automacoes", "campos", "cronograma", "importacao", "notificacoes",
            "recorrencia", "indicadores", "relatorios", "sinalizacao", "versoes",
        ),
        (("conteudo", _("Conteúdo")),),
        vocabulario={"pt-br": {"card": "conteúdo", "cards": "conteúdos"}, "en": {"card": "post", "cards": "posts"}},
    ),
    Kit(
        "recrutamento",
        _("Recrutamento"),
        _(
            "Candidatos com vaga, currículo, pretensão e entrevistador, alertas de candidatos esquecidos, um formulário "
            "de inscrição, a agenda das entrevistas e os currículos em arquivo."
        ),
        (
            "agenda", "aovivo", "aplicativo", "arquivos", "campos", "formularios", "importacao", "notificacoes", "indicadores",
            "relatorios", "sinalizacao", "versoes",
        ),
        (("recrutamento", _("Recrutamento")),),
        vocabulario={"pt-br": {"card": "candidato", "cards": "candidatos"}, "en": {"card": "candidate", "cards": "candidates"}},
    ),
    Kit(
        "simples",
        _("Só tarefas"),
        _("O essencial: um quadro de tarefas da equipe e tarefas que se repetem, sem mais nada na frente."),
        ("aovivo", "aplicativo", "importacao", "notificacoes", "recorrencia"),
        (("tarefas", _("Tarefas da equipe")),),
        recursos_desligados=("varios_fluxos", "cards_filhos", "grupos_de_tarefas", "marcos", "tarefa_vira_card", "cards_secretos"),
    ),
]
POR_CHAVE = {kit.chave: kit for kit in KITS}
