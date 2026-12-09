from django.contrib import admin

from .models import Card, Coluna, Evento, Fluxo, Tag, Tarefa, Vinculo


class ColunaInline(admin.TabularInline):
    model = Coluna
    extra = 0


@admin.register(Fluxo)
class FluxoAdmin(admin.ModelAdmin):
    list_display = ["nome", "organizacao", "privado", "arquivado", "criado_em"]
    list_filter = ["organizacao", "privado", "arquivado"]
    search_fields = ["nome"]
    inlines = [ColunaInline]
    filter_horizontal = ["membros"]


class VinculoInline(admin.TabularInline):
    model = Vinculo
    extra = 0
    raw_id_fields = ["fluxo", "coluna"]


@admin.register(Card)
class CardAdmin(admin.ModelAdmin):
    list_display = ["numero", "titulo", "organizacao", "status", "lider", "prazo"]
    list_filter = ["organizacao", "status", "secreto"]
    search_fields = ["titulo", "numero"]
    raw_id_fields = ["card_pai", "lider", "criado_por"]
    filter_horizontal = ["equipe", "tags"]
    inlines = [VinculoInline]


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ["nome", "cor", "organizacao"]
    list_filter = ["organizacao"]


@admin.register(Tarefa)
class TarefaAdmin(admin.ModelAdmin):
    list_display = ["titulo", "card", "responsavel", "prazo", "prioridade", "concluida_em"]
    list_filter = ["organizacao", "prioridade"]
    search_fields = ["titulo"]
    raw_id_fields = ["card", "responsavel", "concluida_por", "criada_por"]


@admin.register(Evento)
class EventoAdmin(admin.ModelAdmin):
    list_display = ["quando", "tipo", "card", "autor"]
    list_filter = ["tipo"]
    raw_id_fields = ["card", "autor", "fluxo", "de_coluna", "para_coluna"]
