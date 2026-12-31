"""Custom fields: defining them, with a line in the organization's audit log, and saving the cards' values, with a
line in the card's timeline."""

from django.db import transaction

from modulos.campos import valores as comum
from organizacoes import auditoria
from trabalho import servicos as trabalho

from .models import Campo, Opcao, Valor


def _registrar(campo, acao, por):
    auditoria.registrar(campo.organizacao, acao, por, campo=campo.nome, fluxo=campo.fluxo.nome)


@transaction.atomic
def salvar_campo(form, opcoes, *, por=None):
    """Creates or changes a field from its valid form and, for list fields, the valid formset of its choices."""
    novo = form.instance.pk is None
    campo = comum.salvar_campo(form, opcoes)
    _registrar(campo, "campo_criado" if novo else "campo_alterado", por)
    return campo


def apagar_campo(campo, *, por=None):
    """Deletes the field and its values on every card."""
    campo.delete()
    _registrar(campo, "campo_apagado", por)


@transaction.atomic
def salvar_valores(card, valores, autor):
    """Saves the card's values, given as {field: value} with the values of `ValoresForm` (None, "" or an empty list
    for no value), and writes in the card's timeline which fields changed. Returns their names."""
    alterados = comum.salvar(Valor, {"card": card}, valores)
    trabalho.registrar_edicao(card, autor, alterados)
    return alterados


@transaction.atomic
def copiar_card(card, copia, membro, *, prazos=False):
    """Copies the card's values for the fields of the flows the copy is in, which are flows the member sees. Dates come
    along only with `prazos`, like due dates."""
    valores = Valor.objects.filter(card=card, campo__fluxo__vinculos__card=copia).prefetch_related("opcoes")
    if not prazos:
        valores = valores.exclude(campo__tipo=Campo.Tipo.DATA)
    for valor in valores:
        opcoes = list(valor.opcoes.all())
        valor.pk, valor._state.adding, valor.card = None, True, copia
        valor.save()
        valor.opcoes.set(opcoes)


@transaction.atomic
def criar_campo(fluxo, nome, tipo, opcoes=(), *, por=None):
    """Creates a field for something being brought in, with a name the flow does not have yet."""
    existentes = list(fluxo.campos.values_list("nome", flat=True))
    campo = Campo.objects.create(
        organizacao_id=fluxo.organizacao_id,
        fluxo=fluxo,
        nome=comum.nome_livre(nome, existentes),
        tipo=tipo,
        ordem=min(len(existentes) + 1, 32767),
    )
    Opcao.objects.bulk_create(Opcao(campo=campo, nome=opcao[:60]) for opcao in opcoes)
    _registrar(campo, "campo_criado", por)
    return campo


def gravar_em_lote(campo, valores):
    """Saves the field's values for many cards that have none yet, given as {card: value} like in `salvar_valores`. It
    writes nothing in the timelines: whoever calls it creates the cards and says where they came from."""
    comum.gravar_em_lote(Valor, "card", campo, valores)


def exportar_fluxo(fluxo):
    """The flow's fields, with their choices, for flow templates and use kits."""
    campos = [
        {
            "nome": campo.nome,
            "tipo": campo.tipo,
            "no_quadro": campo.no_quadro,
            "somar": campo.somar,
            "ordem": campo.ordem,
            "opcoes": [opcao.nome for opcao in campo.opcoes.all()],
        }
        for campo in fluxo.campos.prefetch_related("opcoes")
    ]
    return {"campos": campos} if campos else None


@transaction.atomic
def importar_fluxo(fluxo, dados, por=None):
    """Creates the fields `exportar_fluxo` gave in the new flow, leaving out names it already has and unknown types."""
    existentes = {nome.casefold() for nome in fluxo.campos.values_list("nome", flat=True)}
    for item in dados.get("campos", []):
        nome = str(item.get("nome", "")).strip()[:60]
        tipo = item.get("tipo")
        if not nome or nome.casefold() in existentes or tipo not in Campo.Tipo.values:
            continue
        ordem = item.get("ordem")
        campo = Campo.objects.create(
            organizacao_id=fluxo.organizacao_id,
            fluxo=fluxo,
            nome=nome,
            tipo=tipo,
            no_quadro=bool(item.get("no_quadro")),
            somar=tipo == Campo.Tipo.NUMERO and bool(item.get("somar")),
            ordem=ordem if isinstance(ordem, int) and 0 <= ordem < 32768 else len(existentes) + 1,
        )
        if campo.tem_opcoes:
            nomes = dict.fromkeys(str(opcao).strip()[:60] for opcao in item.get("opcoes", []) if str(opcao).strip())
            Opcao.objects.bulk_create([Opcao(campo=campo, nome=opcao) for opcao in nomes])
        existentes.add(nome.casefold())
        _registrar(campo, "campo_criado", por)
