import csv
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import formats, timezone
from django.utils.dateparse import parse_date
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import slugify
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from organizacoes.acesso import com_organizacao
from trabalho.models import Card, Fluxo

from . import folha as contas
from . import servicos
from .forms import CronometroForm, PrevisaoForm, RegistroForm
from .models import MAXIMO_DE_MINUTOS, Cronometro, Registro
from .templatetags.horas import horas as formatar

# the team page's periods
ATALHOS = ("semana", "mes", "mes_passado")
MAXIMO_DE_DIAS = 3 * 366


def _voltar(request, padrao):
    """Back to the page in `voltar` when it belongs to this site, otherwise to the default address."""
    destino = request.POST.get("voltar") or request.GET.get("voltar")
    if destino and url_has_allowed_host_and_scheme(destino, {request.get_host()}, request.is_secure()):
        return redirect(destino)
    return redirect(padrao)


def _card(membro, numero):
    """The card, when the member sees it and the module is on where it is."""
    card = get_object_or_404(Card.objects.visiveis_para(membro).prefetch_related("vinculos"), numero=numero)
    if not servicos.disponivel_no_card(card.vinculos.all()):
        raise Http404(_("O registro de horas está desligado nos fluxos deste card."))
    return card


def _endereco_do_card(organizacao, card):
    return reverse("trabalho:card", args=[organizacao.slug, card.numero])


def _data(texto):
    try:
        return parse_date(texto or "")
    except ValueError:
        return None


def _pessoas(organizacao):
    """The organization's people, for the person filters."""
    return get_user_model().objects.filter(participacoes__organizacao=organizacao).order_by("nome", "email")


def _pessoa_pedida(request, organizacao):
    """The id of the person chosen in `pessoa`, when they are in the organization."""
    pedido = request.GET.get("pessoa", "")
    if pedido.isdigit() and _pessoas(organizacao).filter(pk=int(pedido)).exists():
        return int(pedido)
    return None


@com_organizacao(modulo="horas")
def folha(request, organizacao, membro):
    """A person's week: their hours by card and day, and the entries. Each member sees their own week; with
    "horas.gerenciar", anyone's."""
    gerencia = membro.pode("horas.gerenciar")
    if not (membro.pode("horas.registrar") or gerencia):
        raise PermissionDenied
    hoje = timezone.localdate()
    esta_semana = contas.segunda_de(hoje)
    segunda = min(contas.segunda_de(_data(request.GET.get("semana")) or hoje), esta_semana)
    pessoa_id = (_pessoa_pedida(request, organizacao) if gerencia else None) or membro.usuario_id
    semana = contas.semana(membro, pessoa_id, segunda)
    for registro in semana.registros:
        registro.pode_corrigir = registro.card_visivel and servicos.pode_corrigir(membro, registro)
    return render(
        request,
        "horas/folha.html",
        {
            "semana": semana,
            "segunda": segunda,
            "domingo": segunda + timedelta(days=6),
            "anterior": (segunda - timedelta(days=7)).isoformat(),
            "seguinte": (segunda + timedelta(days=7)).isoformat() if segunda < esta_semana else None,
            "e_esta_semana": segunda == esta_semana,
            "hoje": hoje,
            "pessoa": get_user_model().objects.get(pk=pessoa_id),
            "e_minha": pessoa_id == membro.usuario_id,
            "pessoas": _pessoas(organizacao) if gerencia else None,
            "gerencia": gerencia,
        },
    )


def _periodo(request):
    """The team page's days: `de` and `ate` when they make a valid range, or one of the shortcuts (this month by
    default). Returns the two days and the shortcut, if one was used."""
    hoje = timezone.localdate()
    de, ate = _data(request.GET.get("de")), _data(request.GET.get("ate"))
    if de and ate and de <= ate and (ate - de).days < MAXIMO_DE_DIAS:
        return de, ate, None
    atalho = request.GET.get("periodo") if request.GET.get("periodo") in ATALHOS else "mes"
    if atalho == "semana":
        return contas.segunda_de(hoje), hoje, atalho
    if atalho == "mes_passado":
        ultimo = hoje.replace(day=1) - timedelta(days=1)
        return ultimo.replace(day=1), ultimo, atalho
    return hoje.replace(day=1), hoje, atalho


def _filtros(request, organizacao, membro):
    de, ate, atalho = _periodo(request)
    fluxos = Fluxo.objects.visiveis_para(membro).order_by("nome")
    pedido = request.GET.get("fluxo", "")
    fluxo = fluxos.filter(pk=int(pedido)).first() if pedido.isdigit() else None
    return de, ate, atalho, fluxos, fluxo, _pessoa_pedida(request, organizacao)


@com_organizacao(modulo="horas", permissao="horas.gerenciar")
def equipe(request, organizacao, membro):
    """The team's hours over a period, by card and by person, for one flow or person when chosen."""
    de, ate, atalho, fluxos, fluxo, pessoa_id = _filtros(request, organizacao, membro)
    return render(
        request,
        "horas/equipe.html",
        {
            "de": de,
            "ate": ate,
            "atalho": atalho,
            "atalhos": (("semana", _("Esta semana")), ("mes", _("Este mês")), ("mes_passado", _("Mês passado"))),
            "fluxos": fluxos,
            "fluxo": fluxo,
            "pessoas": _pessoas(organizacao),
            "pessoa_id": pessoa_id,
            "equipe": contas.equipe(membro, de, ate, fluxo, pessoa_id),
            "parametros": request.GET.urlencode(),
        },
    )


@com_organizacao(modulo="horas", permissao="horas.gerenciar")
def planilha(request, organizacao, membro):
    """The entries of the team page, one per line, as CSV for a spreadsheet in the person's language."""
    de, ate, _atalho, _fluxos, fluxo, pessoa_id = _filtros(request, organizacao, membro)
    registros = (
        contas.registros_da_equipe(membro, de, ate, fluxo, pessoa_id)
        .select_related("card", "pessoa", "corrigido_por")
        .order_by("dia", "pessoa__nome", "card__numero", "pk")
    )
    visiveis = set(Card.objects.visiveis_para(membro).filter(pk__in=registros.values("card_id")).values_list("pk", flat=True))
    decimal = formats.get_format("DECIMAL_SEPARATOR")

    resposta = HttpResponse(content_type="text/csv; charset=utf-8")
    nome = f"{slugify(_('horas'))}-{slugify(fluxo.nome) + '-' if fluxo else ''}{de.isoformat()}-{ate.isoformat()}.csv"
    resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    resposta.write("﻿")  # so spreadsheets open it as UTF-8
    escritor = csv.writer(resposta, delimiter=";" if decimal == "," else ",")
    escritor.writerow(
        [_("Dia"), _("Pessoa"), _("Número"), _("Card"), _("Horas"), _("Minutos"), _("O que foi feito"), _("Corrigido por")]
    )
    for registro in registros:
        visivel = registro.card_id in visiveis
        escritor.writerow(
            [
                formats.date_format(registro.dia, "SHORT_DATE_FORMAT"),
                registro.pessoa.nome_de_exibicao if registro.pessoa else _("Alguém que saiu"),
                registro.card.numero if visivel else "",
                registro.card.titulo if visivel else _("Um card que você não vê"),
                formats.number_format(round(registro.minutos / 60, 2), 2),
                registro.minutos,
                registro.descricao,
                registro.corrigido_por.nome_de_exibicao if registro.corrigido_por else "",
            ]
        )
    return resposta


@com_organizacao(modulo="horas")
def card(request, organizacao, membro, numero):
    """All of a card's entries, and the form to record time on it."""
    if not (membro.pode("horas.ver") or membro.pode("horas.registrar")):
        raise PermissionDenied
    card = _card(membro, numero)
    form = RegistroForm()
    if request.method == "POST":
        if not membro.pode("horas.registrar"):
            raise PermissionDenied
        form = RegistroForm(request.POST)
        if form.is_valid():
            dados = form.cleaned_data
            servicos.registrar(card, request.user, dados["dia"], dados["tempo"], dados["descricao"])
            messages.success(
                request,
                _("Tempo registrado no card #%(numero)s: %(tempo)s.") % {"numero": card.numero, "tempo": formatar(dados["tempo"])},
            )
            return _voltar(request, _endereco_do_card(organizacao, card))
    horas = contas.do_card(card, membro)
    for registro in horas.registros:
        registro.pode_corrigir = servicos.pode_corrigir(membro, registro)
    return render(request, "horas/card.html", {"card": card, "horas": horas, "form": form})


@require_POST
@com_organizacao(modulo="horas")
def previstas(request, organizacao, membro, numero):
    """Sets or takes away the hours planned for the card."""
    if not servicos.pode_prever(membro):
        raise PermissionDenied
    card = _card(membro, numero)
    form = PrevisaoForm(request.POST)
    if form.is_valid():
        minutos = form.cleaned_data["previstas"]
        servicos.prever(card, minutos, request.user)
        if minutos:
            messages.success(request, _("Horas previstas: %(tempo)s.") % {"tempo": formatar(minutos)})
        else:
            messages.success(request, _("O card ficou sem horas previstas."))
    else:
        messages.error(request, form.errors["previstas"][0])
    return _voltar(request, _endereco_do_card(organizacao, card))


@require_POST
@com_organizacao(modulo="horas", permissao="horas.registrar")
def iniciar(request, organizacao, membro, numero):
    """Starts the member's timer on the card; one running elsewhere stops and records its time first."""
    card = _card(membro, numero)
    form = CronometroForm(request.POST)
    descricao = form.cleaned_data["descricao"] if form.is_valid() else ""
    anterior = servicos.iniciar(membro, card, descricao)
    if anterior is not None:
        messages.success(
            request,
            _("Tempo registrado no card #%(anterior)s: %(tempo)s. O cronômetro agora conta no card #%(numero)s.")
            % {"anterior": anterior.card.numero, "tempo": formatar(anterior.minutos), "numero": card.numero},
        )
    else:
        messages.success(request, _("Cronômetro ligado no card #%(numero)s.") % {"numero": card.numero})
    return _voltar(request, _endereco_do_card(organizacao, card))


@require_POST
@com_organizacao(modulo="horas", permissao="horas.registrar")
def cronometro(request, organizacao, membro):
    """Stops the member's timer (`acao=parar`, recording the time) or throws it away (`acao=descartar`)."""
    painel = reverse("trabalho:painel", args=[organizacao.slug])
    if not Cronometro.objects.filter(membro=membro).exists():
        messages.info(request, _("Seu cronômetro não estava ligado."))
        return _voltar(request, painel)
    if request.POST.get("acao") == "descartar":
        servicos.descartar(membro)
        messages.success(request, _("Cronômetro descartado, sem registrar o tempo."))
        return _voltar(request, painel)
    registro = servicos.parar(membro)
    if registro is None:
        messages.info(request, _("O cronômetro contou menos de um minuto: nada foi registrado."))
    elif registro.minutos == MAXIMO_DE_MINUTOS:
        messages.warning(
            request,
            _(
                "O cronômetro passou de 24 horas, e o card #%(numero)s ficou com 24 horas, o máximo de um registro. "
                "Corrija o registro se ele ficou ligado sem querer."
            )
            % {"numero": registro.card.numero},
        )
    else:
        messages.success(
            request,
            _("Tempo registrado no card #%(numero)s: %(tempo)s.") % {"numero": registro.card.numero, "tempo": formatar(registro.minutos)},
        )
    return _voltar(request, painel)


@com_organizacao(modulo="horas")
def registro(request, organizacao, membro, pk):
    """Changes an entry, or deletes it with `acao=apagar`: one's own, or anyone's with "horas.gerenciar"."""
    registro = get_object_or_404(
        Registro.objects.filter(organizacao=organizacao, card__in=Card.objects.visiveis_para(membro)).select_related(
            "card", "pessoa", "corrigido_por"
        ),
        pk=pk,
    )
    if not servicos.pode_corrigir(membro, registro):
        raise PermissionDenied
    semana = f"{reverse('horas:folha', args=[organizacao.slug])}?semana={registro.dia.isoformat()}"
    if registro.pessoa_id != membro.usuario_id and registro.pessoa_id:
        semana += f"&pessoa={registro.pessoa_id}"
    if request.method == "POST":
        if request.POST.get("acao") == "apagar":
            servicos.apagar(registro)
            messages.success(request, _("Registro apagado."))
            return _voltar(request, semana)
        form = RegistroForm(request.POST)
        if form.is_valid():
            dados = form.cleaned_data
            servicos.corrigir(registro, request.user, dados["dia"], dados["tempo"], dados["descricao"])
            messages.success(request, _("Registro salvo."))
            return _voltar(request, semana)
    else:
        form = RegistroForm(initial={"dia": registro.dia, "tempo": registro.minutos, "descricao": registro.descricao})
    return render(request, "horas/registro.html", {"registro": registro, "form": form, "semana": semana})
