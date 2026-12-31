"""The module's color signals: the due date coming, a card standing still and a card far over its column's expected
time. The core already paints an overdue card red and a card over the expected time yellow (trabalho/cores.py)."""

from django.db.models import Max
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from modulos import AMARELO, VERMELHO, SinalDeCor
from trabalho.models import Card, Coluna, Evento

from .models import Configuracao


def configuracoes(fluxos):
    """The configuration of each flow (by id), with the defaults for flows that never changed theirs."""
    salvas = {configuracao.fluxo_id: configuracao for configuracao in Configuracao.objects.filter(fluxo_id__in=fluxos)}
    return {fluxo: salvas.get(fluxo) or Configuracao(fluxo_id=fluxo) for fluxo in fluxos}


def sinais_de_cor(vinculos):
    abertos = [vinculo for vinculo in vinculos if vinculo.card.aberto]
    if not abertos:
        return
    regras_por_fluxo = configuracoes({vinculo.fluxo_id for vinculo in abertos})
    agora = timezone.now()
    ultima_atividade = dict(
        Evento.objects.filter(card_id__in={vinculo.card_id for vinculo in abertos})
        .values("card_id")
        .annotate(ultima=Max("quando"))
        .values_list("card_id", "ultima")
    )
    for vinculo in abertos:
        regras = regras_por_fluxo[vinculo.fluxo_id]
        yield from _prazo(vinculo, regras)
        # one that waits for somebody only has its due date to look after
        if vinculo.card.status == Card.Status.AGUARDANDO:
            continue
        yield from _coluna(vinculo, regras, agora)
        # a card in a done column has finished its course in the flow: nothing new on it is expected
        if vinculo.coluna.tipo != Coluna.Tipo.FINALIZADO:
            yield from _parado(vinculo, regras, agora, ultima_atividade.get(vinculo.card_id))


def _prazo(vinculo, regras):
    prazo = vinculo.card.prazo
    if prazo is None or regras.dias_antes_do_prazo is None:
        return
    faltam = (prazo - timezone.localdate()).days
    if not 0 <= faltam <= regras.dias_antes_do_prazo:
        return
    if faltam == 0:
        texto = _("Vence hoje")
    elif faltam == 1:
        texto = _("Vence amanhã")
    else:
        texto = ngettext("Vence em %(n)s dia", "Vence em %(n)s dias", faltam) % {"n": faltam}
    yield vinculo, SinalDeCor("prazo", AMARELO, texto, _("O prazo está chegando"))


def _coluna(vinculo, regras, agora):
    horas = vinculo.coluna.tempo_estimado_horas
    if not horas or regras.coluna_vermelho is None:
        return
    passou = agora - vinculo.entrou_na_coluna_em
    if passou.total_seconds() <= horas * 3600 * regras.coluna_vermelho / 100:
        return
    if passou.days:
        texto = ngettext("Há %(n)s dia na coluna", "Há %(n)s dias na coluna", passou.days) % {"n": passou.days}
    else:
        horas_na_coluna = passou.seconds // 3600
        texto = ngettext("Há %(n)s hora na coluna", "Há %(n)s horas na coluna", horas_na_coluna) % {
            "n": horas_na_coluna
        }
    explicacao = _("Passou de %(limite)s") % {"limite": regras.get_coluna_vermelho_display()}
    yield vinculo, SinalDeCor("coluna", VERMELHO, texto, explicacao)


def _parado(vinculo, regras, agora, ultima):
    if ultima is None:
        return
    dias = (agora - ultima).days
    for limite, cor in ((regras.dias_parado_vermelho, VERMELHO), (regras.dias_parado_amarelo, AMARELO)):
        if limite is not None and dias >= limite:
            texto = ngettext("Parado há %(n)s dia", "Parado há %(n)s dias", dias) % {"n": dias}
            explicacao = _("Nada novo na linha do tempo desde %(data)s") % {
                "data": date_format(timezone.localtime(ultima), "SHORT_DATE_FORMAT")
            }
            yield vinculo, SinalDeCor("parado", cor, texto, explicacao)
            return


def resumo(regras):
    """The flow's signals in words, for its settings page."""
    linhas = []
    if regras.dias_antes_do_prazo is None:
        linhas.append(_("Prazo: sem aviso antes do dia."))
    elif regras.dias_antes_do_prazo == 0:
        linhas.append(_("Prazo: amarelo no dia do prazo."))
    else:
        linhas.append(
            ngettext(
                "Prazo: amarelo quando falta %(n)s dia.",
                "Prazo: amarelo quando faltam %(n)s dias.",
                regras.dias_antes_do_prazo,
            )
            % {"n": regras.dias_antes_do_prazo}
        )
    amarelo, vermelho = regras.dias_parado_amarelo, regras.dias_parado_vermelho
    if amarelo is not None and vermelho is not None:
        linhas.append(
            ngettext(
                "Card parado: amarelo depois de %(amarelo)s dia, vermelho depois de %(vermelho)s.",
                "Card parado: amarelo depois de %(amarelo)s dias, vermelho depois de %(vermelho)s.",
                amarelo,
            )
            % {"amarelo": amarelo, "vermelho": vermelho}
        )
    elif amarelo is not None:
        linhas.append(
            ngettext("Card parado: amarelo depois de %(n)s dia.", "Card parado: amarelo depois de %(n)s dias.", amarelo)
            % {"n": amarelo}
        )
    elif vermelho is not None:
        linhas.append(
            ngettext(
                "Card parado: vermelho depois de %(n)s dia.", "Card parado: vermelho depois de %(n)s dias.", vermelho
            )
            % {"n": vermelho}
        )
    else:
        linhas.append(_("Card parado: sem aviso."))
    if regras.coluna_vermelho is None:
        linhas.append(_("Tempo na coluna: sem vermelho."))
    else:
        linhas.append(
            _("Tempo na coluna: vermelho quando passar de %(limite)s.") % {"limite": regras.get_coluna_vermelho_display()}
        )
    return linhas
