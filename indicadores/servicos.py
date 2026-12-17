from django.db import transaction
from django.db.models import Max, Q
from django.utils.translation import gettext as _

from organizacoes import auditoria

from .models import Indicador, Painel


def _auditar(painel, acao, por):
    """Logs a change to a dashboard shared with the organization. Personal dashboards are their owners' business and
    stay out of the audit log."""
    auditoria.registrar(painel.organizacao, acao, por, painel=painel.nome)


def criar_painel(organizacao, nome, por, *, compartilhado):
    painel = Painel.objects.create(organizacao=organizacao, nome=nome, dono=None if compartilhado else por, criado_por=por)
    if compartilhado:
        _auditar(painel, "painel_criado", por)
    return painel


def alterar_painel(painel, por, *, nome, compartilhado):
    """Renames the dashboard and shares it or keeps it to the person changing it."""
    antes = painel.compartilhado
    painel.nome = nome
    if compartilhado:
        painel.dono = None
    elif antes:
        painel.dono = por
    painel.save(update_fields=["nome", "dono"])
    if antes or compartilhado:
        _auditar(painel, "painel_alterado", por)


def apagar_painel(painel, por):
    if painel.compartilhado:
        _auditar(painel, "painel_apagado", por)
    painel.delete()


def salvar_indicador(indicador, por):
    """Saves a new or changed indicator, keeping the names of its flow and tag in case they are deleted later."""
    indicador.fluxo_nome = indicador.fluxo.nome if indicador.fluxo_id else ""
    indicador.tag_nome = indicador.tag.nome if indicador.tag_id else ""
    if indicador.pk is None:
        ultima = indicador.painel.indicadores.aggregate(maior=Max("ordem"))["maior"]
        indicador.ordem = 0 if ultima is None else ultima + 1
    indicador.save()
    if indicador.painel.compartilhado:
        _auditar(indicador.painel, "painel_alterado", por)
    return indicador


def apagar_indicador(indicador, por):
    painel = indicador.painel
    indicador.delete()
    if painel.compartilhado:
        _auditar(painel, "painel_alterado", por)


@transaction.atomic
def mover_indicador(indicador, por, para_cima):
    """Swaps the indicator with the one before or after it. Returns whether it moved."""
    ordem = list(indicador.painel.indicadores.select_for_update().order_by("ordem", "pk"))
    posicao = next(indice for indice, item in enumerate(ordem) if item.pk == indicador.pk)
    destino = posicao - 1 if para_cima else posicao + 1
    if not 0 <= destino < len(ordem):
        return False
    ordem[posicao], ordem[destino] = ordem[destino], ordem[posicao]
    for numero, item in enumerate(ordem):
        if item.ordem != numero:
            item.ordem = numero
            item.save(update_fields=["ordem"])
    if indicador.painel.compartilhado:
        _auditar(indicador.painel, "painel_alterado", por)
    return True


@transaction.atomic
def criar_sugerido(organizacao, nome, fluxo, por, *, compartilhado):
    """A dashboard already filled with the indicators most teams follow in a flow, which can be changed afterwards.
    The titles are written in the language of whoever creates it."""
    painel = criar_painel(organizacao, nome, por, compartilhado=compartilhado)
    tipo, agrupar, largura = Indicador.Tipo, Indicador.Agrupar, Indicador.Largura
    sugestoes = [
        {"tipo": tipo.NUMERO, "titulo": _("Cards em aberto")},
        {"tipo": tipo.NUMERO, "titulo": _("Cards atrasados"), "prazo": Indicador.Prazo.ATRASADOS},
        {"tipo": tipo.LEAD_TIME, "titulo": _("Lead time"), "status": ""},
        {"tipo": tipo.AGRUPADO, "titulo": _("Cards em cada coluna"), "agrupar_por": agrupar.COLUNA, "largura": largura.METADE},
        {"tipo": tipo.VAZAO, "titulo": _("Cards terminados por semana"), "status": "", "largura": largura.METADE},
        {"tipo": tipo.AGRUPADO, "titulo": _("Cards por líder"), "agrupar_por": agrupar.LIDER, "largura": largura.METADE},
        {
            "tipo": tipo.LISTA, "titulo": _("Vencem nos próximos 7 dias"), "prazo": Indicador.Prazo.SEMANA,
            "largura": largura.METADE,
        },
    ]
    for ordem, campos in enumerate(sugestoes):
        Indicador.objects.create(painel=painel, fluxo=fluxo, fluxo_nome=fluxo.nome, ordem=ordem, **campos)
    return painel


def dados_pessoais(usuario, organizacoes):
    """The dashboards the person keeps for themself, and the shared ones they created."""
    paineis = (
        Painel.objects.filter(Q(dono=usuario) | Q(criado_por=usuario), organizacao_id__in=organizacoes)
        .select_related("organizacao")
        .prefetch_related("indicadores")
        .order_by("organizacao__slug", "pk")
    )
    return {
        "paineis": [
            {
                "organizacao": painel.organizacao.slug,
                "nome": painel.nome,
                "compartilhado": painel.compartilhado,
                "criado_em": painel.criado_em.isoformat(),
                "indicadores": [indicador.titulo for indicador in painel.indicadores.all()],
            }
            for painel in paineis
        ]
    }
