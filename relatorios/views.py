from datetime import timedelta
from decimal import Decimal

from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.text import slugify
from django.utils.translation import gettext as _

from modulos.registro import ligado_no_fluxo
from organizacoes.acesso import com_organizacao
from trabalho import planilhas
from trabalho.models import Fluxo

from . import graficos, metricas

PERMISSAO = "relatorios.ver"
PERIODOS = (30, 90, 365)
PADRAO = 90
# the longest custom period, in days
MAXIMO = 3 * 366
# how many leads, people and tags each comparison lists
NA_COMPARACAO = 10


def _fluxo(membro, pk):
    fluxo = get_object_or_404(Fluxo.objects.visiveis_para(membro), pk=pk)
    if not ligado_no_fluxo(fluxo, "relatorios"):
        raise Http404
    return fluxo


def _periodo(request):
    """The report's dates: `de` and `ate` when they make a valid range (up to today), or the last `dias` days."""
    hoje = timezone.localdate()
    try:
        de, ate = parse_date(request.GET.get("de", "")), parse_date(request.GET.get("ate", ""))
    except ValueError:
        de = ate = None
    if de and ate:
        ate = min(ate, hoje)
        if de <= ate and (ate - de).days < MAXIMO:
            return de, ate, None
    dias = int(request.GET["dias"]) if request.GET.get("dias") in {str(dias) for dias in PERIODOS} else PADRAO
    return hoje - timedelta(days=dias - 1), hoje, dias


def _horas(delta):
    return delta.total_seconds() / 3600 if delta is not None else 0


def _barra(valor, escala):
    return {"largura": 100 * valor / escala if escala else 0}


def _por_coluna(relatorio):
    escala = max((max(_horas(item["mediana"]), _horas(item["previsto"])) for item in relatorio.por_coluna), default=0)
    linhas = []
    for item in relatorio.por_coluna:
        acima = item["mediana"] is not None and item["previsto"] is not None and item["mediana"] > item["previsto"]
        referencia = 100 * _horas(item["previsto"]) / escala if item["previsto"] and escala else None
        linhas.append({**item, **_barra(_horas(item["mediana"]), escala), "acima": acima, "referencia": referencia})
    return linhas


def _wip(relatorio):
    escala = max((max(item["total"], item["limite"] or 0) for item in relatorio.wip), default=0)
    linhas = []
    for item in relatorio.wip:
        acima = item["limite"] is not None and item["total"] > item["limite"]
        referencia = 100 * item["limite"] / escala if item["limite"] and escala else None
        linhas.append({**item, **_barra(item["total"], escala), "acima": acima, "referencia": referencia})
    return linhas


def _nome(chave, dimensao):
    if chave is None:
        return _("Sem líder")
    return chave.nome_de_exibicao if dimensao != "tag" else chave.nome


@com_organizacao(modulo="relatorios", permissao=PERMISSAO)
def fluxo(request, organizacao, membro, fluxo):
    """The flow's report for a period, over the cards the member may see."""
    fluxo = _fluxo(membro, fluxo)
    de, ate, dias = _periodo(request)
    relatorio = metricas.calcular(fluxo, membro, de, ate)
    comparacoes = metricas.comparacoes(relatorio)
    titulos = {"lider": _("Por líder"), "equipe": _("Por pessoa da equipe"), "tag": _("Por tag")}
    contexto = {
        "fluxo": fluxo,
        "relatorio": relatorio,
        "de": de,
        "ate": ate,
        "dias": dias,
        "periodos": PERIODOS,
        "vazao": graficos.vazao(relatorio.vazao),
        "por_coluna": _por_coluna(relatorio),
        "wip": _wip(relatorio),
        "comparacoes": [
            {
                "titulo": titulos[dimensao],
                "itens": [{**item, "nome": _nome(item["chave"], dimensao)} for item in itens[:NA_COMPARACAO]],
                "mais": max(0, len(itens) - NA_COMPARACAO),
            }
            for dimensao, itens in comparacoes.items()
        ],
        "consulta": request.GET.urlencode(),
    }
    return render(request, "relatorios/fluxo.html", contexto)


def _dias(delta):
    if delta is None:
        return None
    return round(Decimal(delta.total_seconds()) / 86400, 1)


@com_organizacao(modulo="relatorios", permissao=PERMISSAO)
def planilha(request, organizacao, membro, fluxo, formato="csv"):
    """The cards that were in the flow during the period, one line per stay, with their dates, their lead time and
    the days they spent in each column, for a spreadsheet: CSV or Excel."""
    fluxo = _fluxo(membro, fluxo)
    de, ate, _dias_do_periodo = _periodo(request)
    relatorio = metricas.calcular(fluxo, membro, de, ate)
    inicio = metricas.inicio_do_dia(de)
    atuais = dict(fluxo.vinculos.values_list("card_id", "coluna__nome"))

    tabela = planilhas.Planilha(
        nome=f"{slugify(fluxo.nome) or 'fluxo'}-{de.isoformat()}-{ate.isoformat()}",
        titulo=fluxo.nome,
        cabecalho=[
            _("Número"), _("Título"), _("Status"), _("Coluna atual"), _("Líder"), _("Equipe"), _("Tags"), _("Prazo"),
            _("Entrou no fluxo"), _("Terminou"), _("Saiu do fluxo"), _("Lead time (dias)"),
        ]
        + [_("Dias em %(coluna)s") % {"coluna": coluna.nome} for coluna in relatorio.colunas],
    )
    for passagem in relatorio.passagens:
        comeco = passagem.entrou or (passagem.estadias[0].inicio if passagem.estadias else None)
        if comeco is None or (passagem.saiu is not None and passagem.saiu < inicio):
            continue
        card = relatorio.cards[passagem.card_id]
        por_coluna = {}
        for estadia in passagem.estadias:
            por_coluna[estadia.coluna_id] = por_coluna.get(estadia.coluna_id, timedelta()) + estadia.duracao(
                relatorio.agora
            )
        tabela.adicionar(
            [
                card.numero,
                card.titulo,
                card.get_status_display(),
                atuais.get(card.pk, "") if passagem.saiu is None else "",
                card.lider.nome_de_exibicao if card.lider else "",
                ", ".join(pessoa.nome_de_exibicao for pessoa in card.equipe.all()),
                ", ".join(tag.nome for tag in card.tags.all()),
                card.prazo,
                passagem.entrou,
                passagem.terminou,
                passagem.saiu,
                _dias(passagem.lead_time),
            ]
            + [_dias(por_coluna.get(coluna.pk)) for coluna in relatorio.colunas]
        )
    return planilhas.resposta(tabela, formato)
