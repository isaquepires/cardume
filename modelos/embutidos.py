"""The flow templates that come with Cardume. Their names follow the language of whoever uses them."""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

from trabalho.models import Coluna

ENTRADA, ANDAMENTO, FINALIZADO = Coluna.Tipo.ENTRADA, Coluna.Tipo.ANDAMENTO, Coluna.Tipo.FINALIZADO


@dataclass(frozen=True)
class Embutido:
    chave: str
    nome: str
    descricao: str
    # (name, type, WIP limit, expected hours)
    colunas: tuple

    def colunas_para_criar(self):
        return [
            {"nome": str(nome), "tipo": tipo, "limite_wip": limite, "tempo_estimado_horas": horas}
            for nome, tipo, limite, horas in self.colunas
        ]


EMBUTIDOS = [
    Embutido(
        "vendas",
        _("Vendas"),
        _("Do primeiro contato ao fechamento, com tempo previsto para responder e um limite de propostas abertas."),
        (
            (_("Contatos"), ENTRADA, None, 48),
            (_("Qualificação"), ANDAMENTO, None, 72),
            (_("Proposta enviada"), ANDAMENTO, 10, 120),
            (_("Negociação"), ANDAMENTO, None, None),
            (_("Fechado"), FINALIZADO, None, None),
        ),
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
    ),
]
POR_CHAVE = {embutido.chave: embutido for embutido in EMBUTIDOS}
