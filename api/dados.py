"""What the API answers for each kind of thing, and what the webhooks send. Field names follow the models, so they
read the same as the code. `absoluto` turns a path into a full address: `request.build_absolute_uri` in a view, the
organization's address (organizacoes.dominios.endereco) in the worker."""

from django.db.models import Prefetch
from django.urls import reverse

from trabalho.models import Vinculo


def com_relacoes(consulta):
    """A card query with what `card` reads, fetched up front."""
    return consulta.select_related("organizacao", "lider", "card_pai", "criado_por").prefetch_related(
        "equipe",
        "tags",
        Prefetch("vinculos", queryset=Vinculo.objects.select_related("fluxo", "coluna").order_by("fluxo__nome", "pk")),
    )


def pessoa(usuario):
    if usuario is None:
        return None
    return {"id": usuario.pk, "nome": usuario.nome_de_exibicao}


def tag(objeto):
    return {"id": objeto.pk, "nome": objeto.nome, "cor": objeto.cor}


def coluna(objeto):
    return {
        "id": objeto.pk,
        "nome": objeto.nome,
        "tipo": objeto.tipo,
        "ordem": objeto.ordem,
        "limite_wip": objeto.limite_wip,
        "tempo_estimado_horas": objeto.tempo_estimado_horas,
        "sem_entrada_a_mao": objeto.sem_entrada_a_mao,
        "responsavel": pessoa(objeto.responsavel),
        "instrucoes": objeto.instrucoes,
    }


def fluxo(objeto, absoluto):
    return {
        "id": objeto.pk,
        "nome": objeto.nome,
        "descricao": objeto.descricao,
        "categoria": objeto.categoria,
        "cor": objeto.cor,
        "privado": objeto.privado,
        "arquivado": objeto.arquivado,
        "colunas": [coluna(item) for item in objeto.colunas.all()],
        "criado_em": objeto.criado_em,
        "url": absoluto(reverse("trabalho:quadro", args=[objeto.organizacao.slug, objeto.pk])),
    }


def card(objeto, absoluto, fluxos_visiveis):
    """The card. `fluxos_visiveis` are the ids of the flows the person sees: a card may also be in a private flow
    they do not, and that one stays out."""
    return {
        "numero": objeto.numero,
        "titulo": objeto.titulo,
        "descricao": objeto.descricao,
        "status": objeto.status,
        "prazo": objeto.prazo,
        "secreto": objeto.secreto,
        "lider": pessoa(objeto.lider),
        "equipe": [pessoa(item) for item in objeto.equipe.all()],
        "tags": [tag(item) for item in objeto.tags.all()],
        "card_pai": objeto.card_pai.numero if objeto.card_pai_id else None,
        "fluxos": [
            {
                "fluxo": vinculo.fluxo_id,
                "fluxo_nome": vinculo.fluxo.nome,
                "coluna": vinculo.coluna_id,
                "coluna_nome": vinculo.coluna.nome,
                "entrou_no_fluxo_em": vinculo.entrou_no_fluxo_em,
                "entrou_na_coluna_em": vinculo.entrou_na_coluna_em,
            }
            for vinculo in objeto.vinculos.all()
            if vinculo.fluxo_id in fluxos_visiveis
        ],
        "criado_por": pessoa(objeto.criado_por),
        "criado_em": objeto.criado_em,
        "atualizado_em": objeto.atualizado_em,
        "finalizado_em": objeto.finalizado_em,
        "url": absoluto(reverse("trabalho:card", args=[objeto.organizacao.slug, objeto.numero])),
    }


def tarefa(objeto):
    return {
        "id": objeto.pk,
        "titulo": objeto.titulo,
        "descricao": objeto.descricao,
        "card": objeto.card.numero if objeto.card_id else None,
        "grupo": {"id": objeto.grupo_id, "nome": objeto.grupo.nome} if objeto.grupo_id else None,
        "responsavel": pessoa(objeto.responsavel),
        "prazo": objeto.prazo,
        "hora": f"{objeto.hora:%H:%M}" if objeto.hora else None,
        "prioridade": objeto.prioridade,
        "tags": [tag(item) for item in objeto.tags.all()],
        "marco": objeto.marco,
        "privada": objeto.privada,
        "concluida": objeto.concluida,
        "concluida_em": objeto.concluida_em,
        "concluida_por": pessoa(objeto.concluida_por),
        "criada_por": pessoa(objeto.criada_por),
        "criada_em": objeto.criada_em,
    }


def comentario(evento):
    return {
        "id": evento.pk,
        "autor": pessoa(evento.autor),
        "texto": evento.texto,
        "mencoes": evento.ids_mencionados,
        "quando": evento.quando,
        "editado_em": evento.editado_em,
    }
