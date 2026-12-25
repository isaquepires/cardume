import json

from django.contrib import messages
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from organizacoes.acesso import com_organizacao

from . import servicos
from .entrega import ESPERAS, FALHAS_PARA_DESLIGAR, MAXIMO_DE_TENTATIVAS
from .forms import WebhookForm
from .models import TESTE, Entrega, Evento, Webhook

DOCUMENTACAO = "https://github.com/isaquepires/cardume/blob/main/docs/API.md#webhooks"
ENTREGAS_NA_PAGINA = 30


def _webhook(organizacao, pk):
    return get_object_or_404(Webhook.objects.select_related("fluxo"), pk=pk, organizacao=organizacao)


def _entregas(objeto):
    """The latest deliveries, each with its event's name and its body ready to read."""
    nomes = {**dict(Evento.choices), TESTE: _("Teste")}
    entregas = list(objeto.entregas.all()[:ENTREGAS_NA_PAGINA])
    for entrega in entregas:
        entrega.nome_do_evento = nomes.get(entrega.evento, entrega.evento)
        entrega.corpo_formatado = json.dumps(entrega.corpo, indent=2, ensure_ascii=False, cls=DjangoJSONEncoder)
    return entregas


@com_organizacao(modulo="webhooks", permissao="webhooks.gerenciar")
def lista(request, organizacao, membro):
    ultima = Entrega.objects.filter(webhook=OuterRef("pk")).order_by("-criada_em", "-pk")
    webhooks = Webhook.objects.filter(organizacao=organizacao).annotate(
        ultima_situacao=Subquery(ultima.values("situacao")[:1]), ultima_em=Subquery(ultima.values("criada_em")[:1])
    )
    return render(request, "webhooks/lista.html", {"webhooks": webhooks, "documentacao": DOCUMENTACAO})


@com_organizacao(modulo="webhooks", permissao="webhooks.gerenciar")
def novo(request, organizacao, membro):
    form = WebhookForm(request.POST or None, organizacao=organizacao)
    if request.method == "POST":
        if Webhook.objects.filter(organizacao=organizacao).count() >= servicos.MAXIMO_DE_WEBHOOKS:
            form.add_error(None, _("A organização já tem %(n)s webhooks.") % {"n": servicos.MAXIMO_DE_WEBHOOKS})
        elif form.is_valid():
            webhook = servicos.salvar(form, request.user)
            messages.success(request, _("Webhook criado. Copie o segredo para o outro sistema conferir as assinaturas."))
            return redirect("webhooks:webhook", slug=organizacao.slug, pk=webhook.pk)
    return render(request, "webhooks/webhook.html", {"form": form, "documentacao": DOCUMENTACAO})


@com_organizacao(modulo="webhooks", permissao="webhooks.gerenciar")
def webhook(request, organizacao, membro, pk):
    objeto = _webhook(organizacao, pk)
    form = WebhookForm(request.POST or None, instance=objeto, organizacao=organizacao)
    if request.method == "POST" and form.is_valid():
        servicos.salvar(form, request.user)
        messages.success(request, _("Webhook salvo."))
        return redirect("webhooks:webhook", slug=organizacao.slug, pk=objeto.pk)
    return render(
        request,
        "webhooks/webhook.html",
        {
            "form": form,
            "webhook": objeto,
            "entregas": _entregas(objeto),
            "documentacao": DOCUMENTACAO,
            "tentativas": MAXIMO_DE_TENTATIVAS,
            "esperas": ESPERAS,
            "falhas_para_desligar": FALHAS_PARA_DESLIGAR,
        },
    )


@require_POST
@com_organizacao(modulo="webhooks", permissao="webhooks.gerenciar")
def acao(request, organizacao, membro, pk):
    """The webhook page's buttons: send a test, make a new secret, delete."""
    objeto = _webhook(organizacao, pk)
    qual = request.POST.get("acao")
    if qual == "apagar":
        servicos.apagar(objeto, request.user)
        messages.success(request, _("Webhook “%(nome)s” apagado.") % {"nome": objeto.nome})
        return redirect("webhooks:lista", slug=organizacao.slug)
    if qual == "segredo":
        servicos.trocar_segredo(objeto, request.user)
        messages.success(request, _("Segredo novo gerado. Troque-o também no outro sistema."))
    elif qual == "testar":
        teste = servicos.testar(objeto, request.user)
        if teste.situacao == Entrega.Situacao.ENTREGUE:
            messages.success(request, _("Teste entregue: o sistema respondeu %(status)s.") % {"status": teste.ultimo_status})
        else:
            messages.error(request, _("O teste não foi entregue: %(erro)s") % {"erro": teste.ultimo_erro})
    return redirect("webhooks:webhook", slug=organizacao.slug, pk=objeto.pk)


@require_POST
@com_organizacao(modulo="webhooks", permissao="webhooks.gerenciar")
def reenviar(request, organizacao, membro, pk):
    item = get_object_or_404(
        Entrega.objects.select_related("webhook__organizacao__plano"),
        pk=pk,
        webhook__organizacao=organizacao,
        situacao=Entrega.Situacao.FALHOU,
    )
    if not item.webhook.ativo:
        messages.error(request, _("Ligue o webhook antes de reenviar."))
    elif servicos.reenviar(item).situacao == Entrega.Situacao.ENTREGUE:
        messages.success(request, _("Entrega reenviada."))
    else:
        messages.error(request, _("Ainda não deu: %(erro)s Novas tentativas vêm sozinhas.") % {"erro": item.ultimo_erro})
    return redirect("webhooks:webhook", slug=organizacao.slug, pk=item.webhook_id)
