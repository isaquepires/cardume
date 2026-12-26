"""What an import will do: where each column of the file goes, the cards that come out of it and what the person needs
to know before going on. The check page and the import itself use the same plan, so what is shown is what is done.

Nothing that was matched to a place gets lost in silence: a value its place does not take (a date nobody understands, a
person who is not in the organization) goes into the card's description, with the column's name, and the check page says
so."""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

from django.utils import formats, timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from modulos.importacao import NAO, SIM, Destino, Leitor, NaoEntendido, normalizar, ordem_das_datas, tem_barras
from modulos.registro import destinos_de_importacao
from trabalho.forms import pessoas_da_organizacao
from trabalho.models import Card, Coluna, Tag, Vinculo
from trabalho.servicos import TarefaNova, colunas_padrao

from .leitura import Tabela

MAXIMO_DE_COLUNAS_NOVAS = 30
# how many of a column's values the check page shows, and how many cards of the sample
EXEMPLOS = 3
AMOSTRA = 10

# the names people and other tools give each place, in Portuguese and English, the surest ones first
DESTINOS = (
    Destino(
        "titulo",
        gettext_lazy("Título"),
        (
            "titulo", "title", "titulo do card", "card name", "nome", "name", "nome da tarefa", "task name", "tarefa", "task",
            "assunto", "subject", "resumo", "summary", "card", "cartao", "nome do cartao", "projeto", "project",
            "negocio", "deal name", "oportunidade", "chamado", "ticket", "item", "atividade", "demanda", "cliente", "client",
        ),
    ),
    Destino(
        "descricao",
        gettext_lazy("Descrição"),
        (
            "descricao", "description", "descricao do card", "card description", "detalhes", "details", "observacoes",
            "observacao", "obs", "notas", "notes", "body", "comentarios", "texto",
        ),
    ),
    Destino(
        "coluna",
        gettext_lazy("Coluna do fluxo"),
        (
            "coluna", "column", "etapa", "stage", "fase", "phase", "estagio", "lista", "list", "list name", "nome da lista",
            "nome do bucket", "bucket name", "bucket", "secao", "section", "section column", "board column",
        ),
    ),
    Destino(
        "status",
        gettext_lazy("Status (ativo, finalizado, cancelado)"),
        (
            "status", "situacao", "estado", "state", "concluido", "concluida", "completed", "finalizado", "finalizada",
            "progresso", "progress",
        ),
    ),
    Destino(
        "prazo",
        gettext_lazy("Prazo"),
        (
            "prazo", "due date", "due", "deadline", "data de vencimento", "vencimento", "data de entrega", "entrega",
            "data limite", "prazo final", "data de conclusao prevista", "previsao", "previsao de entrega", "end date",
        ),
    ),
    Destino(
        "lider",
        gettext_lazy("Líder"),
        (
            "lider", "lead", "leader", "responsavel", "assignee", "assigned to", "atribuido a", "atribuida a", "owner",
            "dono", "encarregado", "responsavel principal",
        ),
    ),
    Destino(
        "equipe",
        gettext_lazy("Equipe"),
        ("equipe", "team", "membros", "members", "participantes", "participants", "envolvidos", "pessoas", "people"),
    ),
    Destino(
        "tags",
        gettext_lazy("Tags"),
        (
            "tags", "tag", "etiquetas", "etiqueta", "labels", "label", "rotulos", "rotulo", "marcadores", "categoria",
            "category", "categorias",
        ),
    ),
    Destino(
        "tarefas",
        gettext_lazy("Tarefas, uma por linha"),
        ("tarefas", "tasks", "checklist", "checklists", "checklist items", "itens da lista de verificacao", "subtarefas", "subtasks"),
        varias=True,
    ),
    Destino("anotar", gettext_lazy("Anotar na descrição, com o nome da coluna"), varias=True),
)

STATUS = {
    **dict.fromkeys(
        ("ativo", "ativa", "active", "aberto", "aberta", "open", "em aberto", "em andamento", "in progress", "doing", "pendente",
         "pending", "a fazer", "to do", "todo", "nao iniciado", "nao iniciada", "not started", "novo", "nova", "new", *NAO),
        Card.Status.ATIVO,
    ),
    **dict.fromkeys(
        ("finalizado", "finalizada", "finished", "concluido", "concluida", "completed", "complete", "done", "feito", "feita",
         "pronto", "fechado", "fechada", "closed", "resolvido", "resolvida", "resolved", "entregue", "delivered", "ganho",
         "won", "100", *SIM),
        Card.Status.FINALIZADO,
    ),
    **dict.fromkeys(
        ("cancelado", "cancelada", "canceled", "cancelled", "perdido", "perdida", "lost", "descartado", "descartada"),
        Card.Status.CANCELADO,
    ),
}  # fmt: skip
# a column called "Status" with anything beyond these is telling the stage of the work
SO_STATUS = {
    "ativo", "ativa", "active", "aberto", "aberta", "open", "finalizado", "finalizada", "finished", "fechado", "fechada", "closed",
    "cancelado", "cancelada", "canceled", "cancelled", *SIM, *NAO,
}  # fmt: skip
# stages that end the work, and the ones that begin it, when the import creates the flow
FINAIS = {
    "concluido", "concluida", "concluidos", "concluidas", "done", "completed", "complete", "finalizado", "finalizada",
    "finalizados", "finished", "feito", "feitos", "pronto", "prontos", "entregue", "entregues", "delivered", "fechado",
    "fechados", "closed", "resolvido", "resolvidos", "resolved", "publicado", "publicados", "published", "ganho", "won",
    "perdido", "lost", "cancelado", "cancelados", "canceled", "cancelled", "arquivado", "archived",
}  # fmt: skip
INICIAIS = {
    "a fazer", "to do", "todo", "backlog", "entrada", "inbox", "novo", "nova", "novos", "new", "ideias", "ideas",
    "nao iniciado", "nao iniciada", "not started", "pendente", "pendentes", "pending", "aberto", "abertos", "open", "lead", "leads",
}  # fmt: skip


@dataclass
class Linha:
    """A card to be created. `coluna` is the column's name as normalized; `modulos` holds the values for the modules'
    places, by the index of the file's column."""

    numero: int
    titulo: str
    descricao: str = ""
    coluna: str = ""
    status: str = Card.Status.ATIVO
    prazo: object = None
    lider: object = None
    equipe: list = field(default_factory=list)
    tags: list = field(default_factory=list)
    tarefas: list = field(default_factory=list)
    comentarios: list = field(default_factory=list)
    modulos: dict = field(default_factory=dict)
    notas: list = field(default_factory=list)

    @property
    def nome_do_status(self):
        return Card.Status(self.status).label


@dataclass
class Problema:
    """Values of one of the file's columns that its place does not take, and that go into the description."""

    cabecalho: str
    explicacao: str
    valores: Counter = field(default_factory=Counter)

    @property
    def total(self):
        return sum(self.valores.values())

    @property
    def exemplos(self):
        return [valor for valor, _quantos in self.valores.most_common(5)]


@dataclass
class ColunaDoArquivo:
    indice: int
    nome: str
    exemplos: list
    destino: str


@dataclass
class EtapaSemColuna:
    """A stage of the file with no column of the same name in the flow: the person says which one takes its cards."""

    chave: str
    nome: str
    quantos: int
    coluna: int


@dataclass
class Plano:
    grupos: list  # the places a column may go to, as (title, destinations) pairs
    colunas_do_arquivo: list
    linhas: list = field(default_factory=list)
    colunas: list = field(default_factory=list)  # of the flow: {"nome", "tipo", "chave", "quantos"}
    etapas: list = field(default_factory=list)
    problemas: list = field(default_factory=list)
    impedimentos: list = field(default_factory=list)
    tags_novas: list = field(default_factory=list)
    sem_titulo: list = field(default_factory=list)
    repetidos: list = field(default_factory=list)
    arquivados: int = 0
    datas_duvidosas: bool = False
    ordem: str = "dmy"
    leitor: object = None
    destinos: dict = field(default_factory=dict)

    @property
    def amostra(self):
        nomes = {coluna["chave"]: coluna["nome"] for coluna in self.colunas}
        return [(linha, nomes.get(linha.coluna, "")) for linha in self.linhas[:AMOSTRA]]

    @property
    def de_fora(self):
        return [coluna.nome for coluna in self.colunas_do_arquivo if not coluna.destino]

    @property
    def comentarios(self):
        return sum(len(linha.comentarios) for linha in self.linhas)

    @property
    def tarefas(self):
        return sum(len(linha.tarefas) for linha in self.linhas)


def grupos_de_destinos(organizacao, fluxo, membro):
    grupos = [(_("Card"), list(DESTINOS))]
    for modulo, destinos in destinos_de_importacao(organizacao, fluxo, membro):
        if destinos:
            grupos.append((modulo.titulo, destinos))
    return grupos


def sugerir(tabela, grupos):
    """Where each of the file's columns seems to go, from their names: first the ones called just like a place (a
    custom field called "Etapa" is that field), then by the other names people use."""
    if tabela.destinos:
        escolhidos = list(tabela.destinos)
    else:
        escolhidos = [""] * len(tabela.cabecalho)
    nomes = [normalizar(nome) for nome in tabela.cabecalho]
    destinos = [destino for _titulo, lista in grupos for destino in lista]

    def casar(destino, candidatos):
        for candidato in candidatos:
            for i, nome in enumerate(nomes):
                if nome == candidato and not escolhidos[i] and (destino.varias or destino.codigo not in escolhidos):
                    if destino.codigo == "tarefas" and _so_numeros(tabela, i):
                        continue  # how many tasks there are, not the tasks
                    escolhidos[i] = destino.codigo

    for destino in destinos:
        casar(destino, [normalizar(destino.titulo)])
    for destino in destinos:
        casar(destino, destino.nomes)

    if "status" in escolhidos and "coluna" not in escolhidos:
        i = escolhidos.index("status")
        if {normalizar(linha[i]) for linha in tabela.linhas if linha[i] is not None} - SO_STATUS:
            escolhidos[i] = "coluna"
    if "titulo" not in escolhidos:
        # the first column that names things: text, with hardly any repetition
        for i, escolhido in enumerate(escolhidos):
            textos = [str(linha[i]) for linha in tabela.linhas if any(letra.isalpha() for letra in str(linha[i] or ""))]
            if not escolhido and len(textos) > len(tabela.linhas) / 2 and len(set(textos)) > len(textos) * 0.8:
                escolhidos[i] = "titulo"
                break
    return escolhidos


def _so_numeros(tabela, i):
    return all(isinstance(linha[i], int | float) or str(linha[i]).isdigit() for linha in tabela.linhas if linha[i] is not None)


def escolhas_iniciais(tabela, fluxo, membro):
    return {
        "destinos": sugerir(tabela, grupos_de_destinos(membro.organizacao, fluxo, membro)),
        "ordem": ordem_das_datas(valor for linha in tabela.linhas for valor in linha if tem_barras(valor)),
        "etapas": {},
        "pular_repetidos": True,
        "arquivados": False,
    }


def planejar(importacao, membro):
    """The plan for the draft, with its table and choices, as the member may carry it out."""
    organizacao, fluxo = membro.organizacao, importacao.fluxo
    tabela, escolhas = Tabela(**importacao.tabela), importacao.escolhas
    grupos = grupos_de_destinos(organizacao, fluxo, membro)
    conhecidos = {destino.codigo: destino for _titulo, lista in grupos for destino in lista}
    # a place may have gone away since it was chosen (a custom field deleted, a module turned off)
    destinos = [codigo if codigo in conhecidos else "" for codigo in escolhas["destinos"]]
    plano = Plano(
        grupos=grupos,
        colunas_do_arquivo=[
            ColunaDoArquivo(i, nome, _exemplos(tabela, i), destinos[i]) for i, nome in enumerate(tabela.cabecalho)
        ],
        ordem=escolhas["ordem"],
        destinos={i: conhecidos[codigo] for i, codigo in enumerate(destinos) if codigo},
    )
    plano.datas_duvidosas = any(tem_barras(linha[i]) for linha in tabela.linhas for i in plano.destinos)
    plano.leitor = Leitor(pessoas_da_organizacao(organizacao), escolhas["ordem"])

    repetidos = Counter(codigo for codigo in destinos if codigo and not conhecidos[codigo].varias)
    for codigo, quantos in repetidos.items():
        if quantos > 1:
            plano.impedimentos.append(
                _("Mais de uma coluna do arquivo vai para “%(destino)s”. Escolha só uma.")
                % {"destino": conhecidos[codigo].titulo}
            )
    if "titulo" not in destinos:
        plano.impedimentos.append(_("Escolha a coluna do arquivo que tem o título dos cards."))
    if plano.impedimentos:
        return plano

    _ler_linhas(plano, tabela, escolhas, membro, fluxo)
    if fluxo is None:
        _colunas_do_fluxo_novo(plano, tabela)
    else:
        _colunas_do_fluxo(plano, fluxo, escolhas["etapas"])
    if not plano.linhas and not plano.impedimentos:
        plano.impedimentos.append(_("Nenhum card para importar."))
    return plano


# the way the reader leaves dates and moments
_MOMENTO_ISO = re.compile(r"\d{4}-\d\d-\d\d(T\d\d:\d\d\S*)?$")


def mostrar(valor):
    """The cell as people read it."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return _("Sim") if valor else _("Não")
    if isinstance(valor, float):
        return formats.localize(valor)
    if isinstance(valor, str) and _MOMENTO_ISO.match(valor):
        try:
            momento = parse_date(valor) or parse_datetime(valor)
        except ValueError:
            momento = None
        if isinstance(momento, datetime):
            momento = timezone.localtime(momento) if timezone.is_aware(momento) else momento
            return formats.date_format(momento, "SHORT_DATETIME_FORMAT")
        return formats.date_format(momento, "SHORT_DATE_FORMAT") if momento else valor
    return str(valor)


def _exemplos(tabela, i):
    vistos = dict.fromkeys(mostrar(linha[i]) for linha in tabela.linhas[:200] if linha[i] is not None)
    return [texto if len(texto) <= 60 else texto[:59] + "…" for texto in list(vistos)[:EXEMPLOS]]


EXPLICACOES = {
    "prazo": gettext_lazy("Datas que não deu para entender"),
    "lider": gettext_lazy("Pessoas que não estão na organização"),
    "equipe": gettext_lazy("Pessoas que não estão na organização"),
    "status": gettext_lazy("Status que não são ativo, finalizado ou cancelado"),
    "tags": gettext_lazy("Tags que não existem na organização, e seu perfil não permite criar"),
}


def _ler_linhas(plano, tabela, escolhas, membro, fluxo):
    organizacao = membro.organizacao
    nomes_das_tags = {normalizar(nome): nome for nome in Tag.objects.filter(organizacao=organizacao).values_list("nome", flat=True)}
    pode_criar_tags = membro.pode("tags.gerenciar")
    ja_no_fluxo = set()
    if fluxo is not None and escolhas["pular_repetidos"]:
        cards = Card.objects.visiveis_para(membro)
        titulos = Vinculo.objects.filter(fluxo=fluxo, card__in=cards).values_list("card__titulo", flat=True)
        ja_no_fluxo = {titulo.strip().casefold() for titulo in titulos}
    problemas = {}

    for posicao, valores in enumerate(tabela.linhas):
        extra = tabela.extras[posicao] if tabela.extras else {}
        if extra.get("arquivado") and not escolhas["arquivados"]:
            plano.arquivados += 1
            continue
        linha = Linha(numero=tabela.numeros[posicao], titulo="")

        def nao_entrou(i, valor, codigo=None, linha=linha):
            texto = mostrar(valor)
            explicacao = EXPLICACOES.get(codigo) or _("Valores que o campo não aceita")
            problema = problemas.setdefault((i, explicacao), Problema(tabela.cabecalho[i], str(explicacao)))
            problema.valores[texto if len(texto) <= 60 else texto[:59] + "…"] += 1
            linha.notas.append(f"{tabela.cabecalho[i]}: {texto}")

        for i, destino in plano.destinos.items():
            if valores[i] is None:
                continue
            _por_no_lugar(linha, i, destino, valores[i], plano.leitor, nao_entrou, tabela.cabecalho[i])

        if not linha.titulo:
            plano.sem_titulo.append(linha.numero)
            continue
        if linha.titulo.casefold() in ja_no_fluxo:
            plano.repetidos.append(linha.numero)
            continue
        if len(linha.titulo) > 200:
            linha.descricao = f"{linha.titulo}\n\n{linha.descricao}".strip()
            linha.titulo = linha.titulo[:199].rstrip() + "…"

        tags = []
        for nome in linha.tags:
            nome = nome[:40].strip()
            chave = normalizar(nome)
            if chave not in nomes_das_tags:
                if not pode_criar_tags:
                    nao_entrou(_indice(plano, "tags"), nome, "tags")
                    continue
                nomes_das_tags[chave] = nome
                plano.tags_novas.append(nome)
            tags.append(nomes_das_tags[chave])
        linha.tags = list(dict.fromkeys(tags))

        linha.tarefas += [TarefaNova(titulo, grupo, feita) for grupo, titulo, feita in extra.get("tarefas", [])]
        for autor, dia, texto in extra.get("comentarios", []):
            quem = " · ".join(filter(None, (autor, mostrar(dia))))
            linha.comentarios.append(f"{quem}\n{texto}" if quem else texto)
        if extra.get("arquivado") and linha.status == Card.Status.ATIVO:
            linha.status = Card.Status.FINALIZADO
        linha.equipe = [pessoa for pessoa in dict.fromkeys(linha.equipe) if pessoa != linha.lider]
        linha.descricao = "\n\n".join(filter(None, (linha.descricao, "\n".join(linha.notas))))
        plano.linhas.append(linha)
    plano.problemas = list(problemas.values())


def _indice(plano, codigo):
    return next(i for i, destino in plano.destinos.items() if destino.codigo == codigo)


def _por_no_lugar(linha, i, destino, valor, leitor, nao_entrou, nome):
    codigo = destino.codigo
    if codigo == "titulo":
        linha.titulo = re.sub(r"\s+", " ", mostrar(valor)).strip()
    elif codigo == "descricao":
        linha.descricao = mostrar(valor)
    elif codigo == "anotar":
        linha.notas.append(f"{nome}: {mostrar(valor)}")
    elif codigo == "coluna":
        linha.coluna = mostrar(valor)
    elif codigo == "tags":
        linha.tags = leitor.lista(mostrar(valor))
    elif codigo == "tarefas":
        linha.tarefas += _tarefas(leitor, valor)
    elif codigo in ("lider", "equipe"):
        pessoas, desconhecidas = _pessoas(leitor, valor)
        if codigo == "lider" and pessoas:
            linha.lider = pessoas.pop(0)
        linha.equipe += pessoas
        for desconhecida in desconhecidas:
            nao_entrou(i, desconhecida, codigo)
    else:
        try:
            if codigo == "status":
                linha.status = _status(valor)
            elif codigo == "prazo":
                linha.prazo = leitor.data(valor)
            else:
                lido = destino.ler(valor, leitor)
                if lido is not None:
                    linha.modulos[i] = lido
        except NaoEntendido:
            nao_entrou(i, valor, codigo)


def _status(valor):
    status = STATUS.get(normalizar(mostrar(valor) if isinstance(valor, bool) else valor))
    if status is None:
        raise NaoEntendido
    return status


def _pessoas(leitor, valor):
    """The people in the cell, and the names nobody in the organization has. The whole cell is tried first: a name may
    be written "Lima, Bia"."""
    try:
        return [leitor.pessoa(valor)], []
    except NaoEntendido:
        pass
    pessoas, desconhecidas = [], []
    for nome in leitor.lista(valor):
        try:
            pessoas.append(leitor.pessoa(nome))
        except NaoEntendido:
            desconhecidas.append(nome)
    return pessoas, desconhecidas


_MARCADA = re.compile(r"^\[(x|X| ?)\]\s*")


def _tarefas(leitor, valor):
    linhas = leitor.linhas(valor)
    if len(linhas) == 1 and ";" in linhas[0]:
        linhas = [parte.strip() for parte in linhas[0].split(";") if parte.strip()]
    tarefas = []
    for linha in linhas:
        marca = _MARCADA.match(linha)
        titulo = linha[marca.end() :] if marca else linha
        if titulo:
            tarefas.append(TarefaNova(titulo, concluida=bool(marca and marca[1].strip())))
    return tarefas


# The flow's columns


def _colunas_do_fluxo_novo(plano, tabela):
    """The columns of the flow the import creates: the board's lists, or the stages in the file; the usual ones when it
    has none."""
    nomes = {}
    for nome in tabela.colunas if tabela.origem == "trello" and _tem(plano, "coluna") else []:
        nomes.setdefault(normalizar(nome), nome)
    for linha in plano.linhas:
        if linha.coluna:
            nomes.setdefault(normalizar(linha.coluna), linha.coluna)
    if len(nomes) > MAXIMO_DE_COLUNAS_NOVAS:
        coluna = plano.colunas_do_arquivo[_indice(plano, "coluna")].nome
        plano.impedimentos.append(
            _("A coluna “%(coluna)s” tem %(n)s valores diferentes: são muitos para virarem colunas do fluxo. Escolha outra.")
            % {"coluna": coluna, "n": len(nomes)}
        )
        return
    if not nomes:
        nomes = {normalizar(nome): nome for nome in colunas_padrao()}
        plano.colunas = [{"nome": nome, "chave": chave, "tipo": None} for chave, nome in nomes.items()]
    else:
        ordem = list(nomes)
        if tabela.origem != "trello":
            # the file gives the stages in the order of its rows, which says little about the work
            ordem.sort(key=lambda chave: 0 if chave in INICIAIS else 2 if chave in FINAIS else 1)
        tem_final = any(chave in FINAIS for chave in ordem) and not all(chave in FINAIS for chave in ordem)
        entrada = next((chave for chave in ordem if chave not in FINAIS), None)
        for chave in ordem:
            tipo = None
            if tem_final:
                tipo = Coluna.Tipo.FINALIZADO if chave in FINAIS else Coluna.Tipo.ANDAMENTO
                tipo = Coluna.Tipo.ENTRADA if chave == entrada else tipo
            plano.colunas.append({"nome": nomes[chave][:80], "chave": chave, "tipo": tipo})
    primeira = next((c["chave"] for c in plano.colunas if c["tipo"] == Coluna.Tipo.ENTRADA), plano.colunas[0]["chave"])
    _contar(plano, lambda chave: chave or primeira)


def _colunas_do_fluxo(plano, fluxo, etapas):
    """The flow's own columns; the stages it does not have go where the person says, or to the intake column."""
    colunas = list(fluxo.colunas.all())
    plano.colunas = [{"nome": coluna.nome, "chave": str(coluna.pk), "tipo": coluna.tipo} for coluna in colunas]
    entrada = next((coluna for coluna in colunas if coluna.tipo == Coluna.Tipo.ENTRADA), colunas[0]).pk
    por_nome = {normalizar(coluna.nome): coluna.pk for coluna in reversed(colunas)}
    pks = {coluna.pk for coluna in colunas}
    sem_coluna = {}

    def coluna_de(chave):
        if not chave:
            return str(entrada)
        if chave in por_nome:
            return str(por_nome[chave])
        return str(etapas[chave] if etapas.get(chave) in pks else entrada)

    for linha in plano.linhas:
        chave = normalizar(linha.coluna) if linha.coluna else ""
        if chave and chave not in por_nome:
            etapa = sem_coluna.setdefault(chave, EtapaSemColuna(chave, linha.coluna, 0, int(coluna_de(chave))))
            etapa.quantos += 1
    plano.etapas = sorted(sem_coluna.values(), key=lambda etapa: -etapa.quantos)
    if len(plano.etapas) > MAXIMO_DE_COLUNAS_NOVAS:
        coluna = plano.colunas_do_arquivo[_indice(plano, "coluna")].nome
        plano.impedimentos.append(
            _("A coluna “%(coluna)s” tem %(n)s valores que não são colunas do fluxo: são muitos. Escolha outra.")
            % {"coluna": coluna, "n": len(plano.etapas)}
        )
        plano.etapas = []
        return
    _contar(plano, coluna_de)


def _contar(plano, coluna_de):
    """Settles the column of each card, and how many go to each."""
    for linha in plano.linhas:
        linha.coluna = coluna_de(normalizar(linha.coluna) if linha.coluna else "")
    quantos = Counter(linha.coluna for linha in plano.linhas)
    for coluna in plano.colunas:
        coluna["quantos"] = quantos[coluna["chave"]]


def _tem(plano, codigo):
    return any(destino.codigo == codigo for destino in plano.destinos.values())
