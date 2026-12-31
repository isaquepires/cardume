from datetime import date, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from modulos import ligado
from organizacoes.acesso import com_organizacao
from trabalho.models import Card, Tarefa

from . import calendario, servicos
from . import ics as icalendar
from .forms import CompromissoForm, instancia, momento
from .models import Assinatura, Compromisso


def _mes_pedido(texto):
    try:
        ano, mes = (int(parte) for parte in texto.split("-"))
        return date(ano, mes, 1)
    except ValueError:
        return timezone.localdate().replace(day=1)


@com_organizacao(modulo="agenda", permissao="agenda.ver")
def mes(request, organizacao, membro):
    """The month's calendar: events, and the due dates of active cards and open tasks the member sees."""
    primeiro = _mes_pedido(request.GET.get("mes", ""))
    so_meus = request.GET.get("meus") == "1"
    semanas = calendario.semanas(primeiro.year, primeiro.month)
    por_dia = calendario.itens(membro, semanas[0][0], semanas[-1][-1], so_meus=so_meus)
    anterior = (primeiro - timedelta(days=1)).replace(day=1)
    seguinte = (primeiro + timedelta(days=32)).replace(day=1)
    return render(
        request,
        "agenda/mes.html",
        {
            "primeiro": primeiro,
            "so_meus": so_meus,
            "hoje": timezone.localdate(),
            "dias_da_semana": semanas[0],
            "semanas": [[(dia, por_dia.get(dia, [])) for dia in semana] for semana in semanas],
            "anterior": anterior.strftime("%Y-%m"),
            "seguinte": seguinte.strftime("%Y-%m"),
            "este_mes": timezone.localdate().strftime("%Y-%m"),
        },
    )


@com_organizacao(modulo="agenda", permissao="agenda.ver")
def compromisso(request, organizacao, membro, pk=None):
    """An event: its page, and the form to create or change it; `acao=apagar` deletes it."""
    if pk is None:
        if not membro.pode("agenda.criar"):
            raise PermissionDenied
        existente, pode_editar = None, True
    else:
        existente = get_object_or_404(
            Compromisso.objects.visiveis_para(membro).select_related("card", "criado_por"), pk=pk
        )
        pode_editar = servicos.pode_editar(membro, existente)
    if request.method == "POST":
        if not pode_editar:
            raise PermissionDenied
        if existente is not None and request.POST.get("acao") == "apagar":
            servicos.apagar(existente, request.user)
            messages.success(request, _("Compromisso %(titulo)s apagado.") % {"titulo": existente.titulo})
            return redirect(f"{reverse('agenda:mes', args=[organizacao.slug])}?mes={timezone.localtime(existente.inicio):%Y-%m}")
        form = CompromissoForm(request.POST, membro=membro, compromisso=existente)
        if form.is_valid():
            salvo = servicos.salvar(
                instancia(form, existente or Compromisso(organizacao=organizacao)),
                form.cleaned_data["participantes"],
                request.user,
            )
            messages.success(request, _("Compromisso %(titulo)s salvo.") % {"titulo": salvo.titulo})
            return redirect("agenda:compromisso", slug=organizacao.slug, pk=salvo.pk)
    elif existente is not None:
        form = CompromissoForm(membro=membro, compromisso=existente)
    else:
        inicial = {"data": request.GET.get("dia") or timezone.localdate(), "participantes": [request.user]}
        if request.GET.get("card", "").isdigit():
            inicial["card"] = int(request.GET["card"])
        form = CompromissoForm(membro=membro, initial=inicial)
    card_visivel = (
        existente is not None
        and existente.card is not None
        and Card.objects.visiveis_para(membro).filter(pk=existente.card_id).exists()
    )
    return render(
        request,
        "agenda/compromisso.html",
        {
            "compromisso": existente,
            "form": form,
            "pode_editar": pode_editar,
            "card_visivel": card_visivel,
            "participantes": existente.participantes.order_by("nome", "email") if existente else [],
        },
    )


@com_organizacao(modulo="agenda", permissao="agenda.ver")
def assinar(request, organizacao, membro):
    """The member's secret address for following the calendar in another app; POST makes a new one."""
    if request.method == "POST":
        servicos.trocar_chave(membro)
        messages.success(request, _("Link novo criado. O anterior parou de funcionar."))
        return redirect("agenda:assinar", slug=organizacao.slug)
    chave = servicos.assinatura(membro).chave
    endereco = request.build_absolute_uri(reverse("agenda:ics", args=[organizacao.slug, chave]))
    return render(request, "agenda/assinar.html", {"endereco": endereco, "webcal": "webcal://" + endereco.split("://", 1)[1]})


def ics(request, slug, chave):
    """The calendar of one member, for apps that subscribe to it. No sign-in: the secret address is the key. It
    carries the events they see and their open tasks with a due date, from two months back to a year ahead."""
    assinatura = (
        Assinatura.objects.select_related("membro__organizacao", "membro__usuario")
        .filter(chave=chave, membro__organizacao__slug=slug)
        .first()
    )
    if assinatura is None or not ligado(assinatura.membro.organizacao, "agenda") or not assinatura.membro.pode("agenda.ver"):
        raise Http404
    membro = assinatura.membro
    organizacao = membro.organizacao
    hoje = timezone.localdate()
    de, ate = hoje - timedelta(days=60), hoje + timedelta(days=366)
    site = request.build_absolute_uri("/").rstrip("/")
    eventos = []
    compromissos = Compromisso.objects.visiveis_para(membro).entre(momento(de), momento(ate))
    for item in compromissos.select_related("card"):
        evento = {
            "uid": f"compromisso-{item.pk}",
            "titulo": item.titulo,
            "descricao": item.descricao,
            "local": item.local,
            "url": site + reverse("agenda:compromisso", args=[slug, item.pk]),
        }
        if item.dia_inteiro:
            evento["dia"] = timezone.localtime(item.inicio).date()
            evento["ate"] = timezone.localtime(item.fim).date()
        else:
            evento["inicio"], evento["fim"] = item.inicio, item.fim
        eventos.append(evento)
    tarefas = Tarefa.objects.visiveis_para(membro).filter(
        responsavel_id=membro.usuario_id, concluida_em__isnull=True, prazo__range=(de, ate)
    )
    for tarefa in tarefas.select_related("card"):
        destino = reverse("trabalho:card", args=[slug, tarefa.card.numero]) if tarefa.card else reverse("trabalho:tarefas", args=[slug])
        evento = {
            "uid": f"tarefa-{tarefa.pk}",
            "titulo": _("Prazo: %(tarefa)s") % {"tarefa": tarefa.titulo},
            "url": site + destino,
        }
        if tarefa.hora is None:
            evento["dia"], evento["ate"] = tarefa.prazo, tarefa.prazo + timedelta(days=1)
        else:
            # a calendar's event cannot have no length
            evento["inicio"] = momento(tarefa.prazo, tarefa.hora)
            evento["fim"] = evento["inicio"] + timedelta(minutes=15)
        eventos.append(evento)
    texto = icalendar.calendario(organizacao.nome, eventos, request.get_host().split(":")[0])
    resposta = HttpResponse(texto, content_type="text/calendar; charset=utf-8")
    resposta["Cache-Control"] = "private, max-age=900"
    return resposta
