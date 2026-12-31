"""The flow templates that come with Cardume: the columns and, for the modules that have some, their setup of the flow
(custom fields, automations, color signal limits), in the format `modulos.registro.importar_fluxo` takes. Their texts
follow the language of whoever uses them, and the flow keeps them in that language."""

from dataclasses import dataclass, field

from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from trabalho.models import Coluna

ENTRADA, ANDAMENTO, FINALIZADO = Coluna.Tipo.ENTRADA, Coluna.Tipo.ANDAMENTO, Coluna.Tipo.FINALIZADO
DIA = 24 * 60


def _textos(valor):
    """The value with its translatable texts turned into text in the current language."""
    if isinstance(valor, dict):
        return {chave: _textos(item) for chave, item in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_textos(item) for item in valor]
    return str(valor) if isinstance(valor, Promise) else valor


def _campo(nome, tipo, *, no_quadro=False, somar=False, opcoes=()):
    return {"nome": nome, "tipo": tipo, "no_quadro": no_quadro, "somar": somar, "opcoes": list(opcoes)}


def _regra(nome, coluna, *, atraso=0, condicoes=None, status="", tarefa=None, prazo_em_dias=0):
    acoes = {"status": status}
    if tarefa:
        acoes["tarefa"] = {"titulo": tarefa, "responsavel": "lider", "prazo_em_dias": prazo_em_dias}
    return {
        "nome": nome,
        "coluna": coluna,
        "gatilho": "entrou",
        "atraso_em_minutos": atraso,
        "condicoes": condicoes or {},
        "acoes": acoes,
    }


def _formulario(nome, descricao, perguntas, contato=()):
    """A public form that drops its answers in the flow's first column. Each question: (label, type, required,
    names the card), plus a list's choices. `contato` says what the first questions tell of the contact who answers, in
    order (None for nothing)."""
    destinos = [f"contatos.{campo}" if campo else "" for campo in contato]
    return {
        "nome": nome,
        "descricao": descricao,
        "coluna": 0,
        "publico": True,
        "perguntas": [
            {
                "rotulo": rotulo,
                "tipo": tipo,
                "obrigatoria": obrigatoria,
                "titulo": titulo,
                "opcoes": list(opcoes),
                "destino": destinos[i] if i < len(destinos) else "",
            }
            for i, (rotulo, tipo, obrigatoria, titulo, *opcoes) in enumerate(perguntas)
        ],
    }


@dataclass(frozen=True)
class Embutido:
    chave: str
    nome: str
    descricao: str
    # (name, type, WIP limit, expected hours)
    colunas: tuple
    # {module code: its setup of the flow}
    modulos: dict = field(default_factory=dict, hash=False, compare=False)

    def colunas_para_criar(self):
        return [
            {"nome": str(nome), "tipo": tipo, "limite_wip": limite, "tempo_estimado_horas": horas}
            for nome, tipo, limite, horas in self.colunas
        ]

    def modulos_para_criar(self):
        return _textos(self.modulos)


EMBUTIDOS = [
    Embutido(
        "vendas",
        _("Vendas"),
        _("Do primeiro contato ao fechamento, com tempo previsto para responder e um limite de propostas abertas."),
        (
            (pgettext_lazy("coluna de vendas", "Contatos"), ENTRADA, None, 48),
            (_("Qualificação"), ANDAMENTO, None, 72),
            (_("Proposta enviada"), ANDAMENTO, 10, 120),
            (_("Negociação"), ANDAMENTO, None, None),
            (_("Fechado"), FINALIZADO, None, None),
        ),
        {
            "campos": {
                "campos": [
                    _campo(_("Valor"), "numero", no_quadro=True, somar=True),
                    _campo(_("Origem"), "lista", opcoes=(_("Indicação"), _("Site"), _("Redes sociais"), _("Outro"))),
                    _campo(_("Produto ou serviço"), "texto"),
                ]
            },
            "automacoes": {
                "regras": [
                    _regra(
                        _("Proposta: cobrar o retorno"), 2, atraso=3 * DIA, condicoes={"status": "aberto"},
                        tarefa=_("Cobrar o retorno da proposta"),
                    ),
                    _regra(_("Fechado: finalizar o card"), 4, status="finalizado"),
                ]
            },
            "sinalizacao": {"dias_antes_do_prazo": 2, "dias_parado_amarelo": 3, "dias_parado_vermelho": 7},
            "formularios": {
                "formularios": [
                    _formulario(
                        _("Pedido de orçamento"),
                        _("Conte o que você precisa e entraremos em contato."),
                        (
                            (_("Seu nome"), "texto", True, True),
                            (_("Empresa"), "texto", False, False),
                            (_("Email"), "email", True, False),
                            (_("Telefone"), "telefone", False, False),
                            (_("O que você precisa?"), "paragrafo", True, False),
                            (_("Arquivos que ajudem a entender o pedido"), "arquivo", False, False),
                        ),
                        contato=("nome", "empresa", "email", "telefone"),
                    )
                ]
            },
        },
    ),
    Embutido(
        "projetos",
        _("Projetos de clientes"),
        _("Do briefing à entrega, com um limite de projetos em produção e o tempo da revisão do cliente."),
        (
            (_("Briefing"), ENTRADA, None, None),
            (_("Em produção"), ANDAMENTO, 5, None),
            (_("Revisão do cliente"), ANDAMENTO, None, 48),
            (_("Ajustes"), ANDAMENTO, None, 24),
            (_("Entregue"), FINALIZADO, None, None),
        ),
        {
            "campos": {
                "campos": [
                    _campo(_("Link dos arquivos"), "link"),
                    _campo(_("Aprovado pelo cliente"), "sim_nao", no_quadro=True),
                    _campo(_("Entrega combinada"), "data", no_quadro=True),
                ]
            },
            "automacoes": {
                "regras": [
                    _regra(
                        _("Revisão: cobrar o retorno do cliente"), 2, atraso=2 * DIA, condicoes={"status": "aberto"},
                        tarefa=_("Cobrar o retorno do cliente"),
                    ),
                ]
            },
        },
    ),
    Embutido(
        "atendimento",
        _("Atendimento"),
        _("Pedidos e chamados de clientes, com prazo para a primeira resposta e para resolver."),
        (
            (_("Novos pedidos"), ENTRADA, None, 4),
            (_("Em atendimento"), ANDAMENTO, None, 24),
            (_("Aguardando o cliente"), ANDAMENTO, None, None),
            (_("Resolvido"), FINALIZADO, None, None),
        ),
        {
            "campos": {
                "campos": [
                    _campo(_("Cliente"), "texto", no_quadro=True),
                    _campo(_("Canal"), "lista", opcoes=(_("Email"), _("WhatsApp"), _("Telefone"), _("Chat"))),
                    _campo(_("Urgência"), "lista", no_quadro=True, opcoes=(_("Baixa"), _("Média"), _("Alta"))),
                ]
            },
            "automacoes": {"regras": [_regra(_("Resolvido: finalizar o card"), 3, status="finalizado")]},
            "sinalizacao": {
                "dias_antes_do_prazo": 1, "dias_parado_amarelo": 1, "dias_parado_vermelho": 2, "coluna_vermelho": 150,
            },
            "formularios": {
                "formularios": [
                    _formulario(
                        _("Abrir um chamado"),
                        _("Descreva o seu pedido. Respondemos por email."),
                        (
                            (_("Assunto"), "texto", True, True),
                            (_("Seu nome"), "texto", True, False),
                            (_("Email"), "email", True, False),
                            (_("Descreva o pedido"), "paragrafo", True, False),
                            (_("Imagens ou arquivos do problema"), "arquivo", False, False),
                        ),
                        contato=(None, "nome", "email"),
                    )
                ]
            },
            # the service inbox's new conversations land in the first column
            "atendimento": {"coluna": 0},
            # and so do the requests made in the client portal
            "portal": {"coluna": 0},
        },
    ),
    Embutido(
        "conteudo",
        _("Conteúdo"),
        _("Da ideia à publicação de posts, artigos e vídeos, com poucos textos em produção de cada vez."),
        (
            (_("Ideias"), ENTRADA, None, None),
            (_("Produzindo"), ANDAMENTO, 3, None),
            (_("Revisão"), ANDAMENTO, None, 24),
            (_("Agendado"), ANDAMENTO, None, None),
            (_("Publicado"), FINALIZADO, None, None),
        ),
        {
            "campos": {
                "campos": [
                    _campo(
                        _("Canais"), "varias", no_quadro=True,
                        opcoes=(_("Instagram"), _("Blog"), _("YouTube"), _("LinkedIn"), _("Newsletter")),
                    ),
                    _campo(_("Data de publicação"), "data", no_quadro=True),
                    _campo(_("Link publicado"), "link"),
                ]
            },
            "automacoes": {"regras": [_regra(_("Publicado: finalizar o card"), 4, status="finalizado")]},
        },
    ),
    Embutido(
        "recrutamento",
        _("Recrutamento"),
        _("Das candidaturas à contratação, com tempo previsto para a triagem."),
        (
            (_("Candidaturas"), ENTRADA, None, None),
            (_("Triagem"), ANDAMENTO, None, 72),
            (_("Entrevistas"), ANDAMENTO, None, None),
            (_("Proposta"), ANDAMENTO, None, 48),
            (_("Contratados"), FINALIZADO, None, None),
        ),
        {
            "campos": {
                "campos": [
                    _campo(_("Vaga"), "texto", no_quadro=True),
                    _campo(_("Currículo"), "link"),
                    _campo(_("Pretensão salarial"), "numero"),
                    _campo(_("Entrevistador"), "pessoa"),
                ]
            },
            "sinalizacao": {"dias_antes_do_prazo": 2, "dias_parado_amarelo": 5, "dias_parado_vermelho": 10},
            "formularios": {
                "formularios": [
                    _formulario(
                        _("Candidatura"),
                        _("Conte um pouco sobre você e a vaga que te interessa."),
                        (
                            (_("Nome"), "texto", True, True),
                            (_("Email"), "email", True, False),
                            (_("Telefone"), "telefone", False, False),
                            (_("Vaga"), "texto", True, False),
                            (_("Currículo"), "arquivo", False, False),
                            (_("Link do currículo ou do LinkedIn"), "texto", False, False),
                            (_("Por que você quer trabalhar conosco?"), "paragrafo", False, False),
                        ),
                    )
                ]
            },
        },
    ),
    Embutido(
        "implantacao",
        _("Implantação de clientes"),
        _("Os primeiros passos de cada cliente novo, das boas-vindas ao acompanhamento."),
        (
            (_("Boas-vindas"), ENTRADA, None, 24),
            (_("Configuração"), ANDAMENTO, None, None),
            (_("Treinamento"), ANDAMENTO, None, None),
            (_("Acompanhamento"), ANDAMENTO, None, None),
            (_("Concluído"), FINALIZADO, None, None),
        ),
        {
            "campos": {
                "campos": [
                    _campo(_("Plano contratado"), "lista", no_quadro=True, opcoes=(_("Básico"), _("Profissional"), pgettext_lazy("plano", "Empresa"))),
                    _campo(_("Data de início"), "data"),
                ]
            },
            "automacoes": {
                "regras": [
                    _regra(
                        _("Boas-vindas: agendar a reunião"), 0, tarefa=_("Agendar a reunião de boas-vindas"),
                        prazo_em_dias=2,
                    ),
                ]
            },
        },
    ),
    Embutido(
        "tarefas",
        _("Tarefas da equipe"),
        _("Um quadro simples para o dia a dia: o que fazer, o que está sendo feito e o que já foi feito."),
        (
            (_("A fazer"), ENTRADA, None, None),
            (_("Fazendo"), ANDAMENTO, 5, None),
            (_("Feito"), FINALIZADO, None, None),
        ),
    ),
]
POR_CHAVE = {embutido.chave: embutido for embutido in EMBUTIDOS}
