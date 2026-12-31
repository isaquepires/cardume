"""The module registry: which modules the installation has, which ones each organization may use (its plan) and which
ones it has turned on."""

import re
from dataclasses import dataclass, field

from django.apps import apps
from django.db.models import prefetch_related_objects
from django.utils.module_loading import import_string

CODIGO_VALIDO = re.compile(r"^[a-z][a-z0-9-]{1,30}$")


@dataclass(frozen=True)
class ItemDeMenu:
    """A link in the side menu. `url` is the name of a module route that takes only the organization's slug; `icone`
    is its drawing, the `d` of an SVG path made of lines in a 24 by 24 box (see modulos/icones.py), or the name of
    one of the core's."""

    titulo: str
    url: str
    icone: str = "modulo"


@dataclass(frozen=True)
class Permissao:
    """Something a member may do. Admins can do everything; the built-in member and guest profiles get the permissions
    marked for them (`membros`, `convidados`); custom profiles get the ones the organization's admins tick.

    The code is `<area>.<action>`, such as `cards.editar`; a module's codes start with the module's code
    (`horas.registrar`)."""

    codigo: str
    titulo: str
    membros: bool = True
    convidados: bool = False


AMARELO = "amarelo"
VERMELHO = "vermelho"


@dataclass(frozen=True)
class SinalDeCor:
    """A color on a card's face on the board: yellow (`AMARELO`) asks for attention, red (`VERMELHO`) for action.

    `chave` says what the signal is about (`prazo`, `coluna`, `parado`...): a card shows only the strongest signal of
    each key, and the one with the key `prazo` takes the place of the due date on the card face. `texto` is short and
    shows on the card; `explicacao` shows when the pointer rests on it."""

    chave: str
    cor: str
    texto: str
    explicacao: str = ""


@dataclass(frozen=True)
class Aviso:
    """Something a module tells people about by email, through the notifications module: `codigo` starts with the
    module's code, `titulo` names it in the person's notification settings ("When I am added to an event") and
    `frase` is the sentence of the email, untranslated (gettext_noop), naming %(autor)s and the values of the
    signal's `dados`. `valores`, optional, is the dotted path of a function that receives those `dados` and returns
    the sentence's values, called when the email is written, in the reader's language (for dates and the like)."""

    codigo: str
    titulo: str
    frase: str
    valores: str | None = None


@dataclass(frozen=True)
class Detalhe:
    """A line a module adds to a card's face on the board, under its tags: `rotulo` names it, `texto` is the value.
    `planilha`, when given, is the value in a downloaded spreadsheet instead of the text: a number or a date, or
    the whole text of a value the face shortens. With `permissao`, a permission's code, only the members who have it
    get the line."""

    rotulo: str
    texto: str
    planilha: object = None
    permissao: str = ""


@dataclass(frozen=True)
class Modulo:
    """What a module tells the core about itself. Set it as the `modulo` attribute of the app's AppConfig.

    - `codigo`: short and unique, also the start of its URLs (`/o/<slug>/<codigo>/`) and their namespace;
    - `paineis`: places in the core's pages (`card`, `quadro`, `visoes`, `configurar_fluxo`, `tarefa`, `apagar_tarefa`, `virar_card`, `apagar_card`, `novo_grupo`, `grupo_de_tarefas`,
      `novo_fluxo`, `painel`, `painel_colunas`, `configuracoes`, `topo`, `menu_da_conta`, `cabeca`) and the template the module renders in each one;
      `visoes` adds a way to see a flow next to its board and list, a link marked `aria-current` when `visao` is the
      module's; `apagar_tarefa`, beside the button that deletes a task, says what of the module's goes with it, `virar_card` does so where a task becomes a card, and `apagar_card` does the same for a card, as `<li>`s; `novo_grupo` is beside the form that adds a group of tasks to a card, and `grupo_de_tarefas` beside the ones that change a `grupo`; `cabeca` is inside the `<head>` of every page of the organization, public ones included. A
      module may have places in its own pages for the ones that build on it: the contact's page (`contato`), the
      service inbox (`atendimento`), the buttons of the list of contacts (`contatos`);
    - `urls`: path of the module's URL module, if it has pages;
    - `permissoes`: what members may do in the module, checked with `membro.pode(codigo)`;
    - `ligado_por_padrao`: whether organizations that never chose start with it on;
    - `requer`: codes of other modules it builds on (the service inbox needs contacts); it is only on where they are
      on too, choosing it turns them on, and it may use their code and data;
    - `por_fluxo`: whether it can also be turned off in a single flow (in the flow's settings), for modules whose
      work belongs to flows (custom fields, automations, color signals); the core then leaves that flow's links out
      of the module's card face hooks and the flow's pages out of its panels, and the module checks
      `ligado_no_fluxo` in its own code;
    - `periodicas`: dotted paths of functions the worker (`manage.py trabalhador`) calls every round, with no
      arguments; each one checks for itself which organizations have the module on;
    - `sinais_de_cor`: dotted path of a function that receives flow links (with their card, flow and column loaded,
      possibly from several flows) and yields `(vinculo, SinalDeCor)` pairs; the core calls it for the board and the
      card page of organizations that have the module on;
    - `detalhes_da_capa`: the same, yielding `(vinculo, Detalhe)` pairs, for the lines the card faces on the board
      show under the title;
    - `resumos_das_colunas`: dotted path of a function that receives a flow and the query of its links on the board (the
      ones the member sees, after the filters, in no need of loading: a flow piles up thousands) and yields `(column id,
      Detalhe)` pairs, for a line at the top of the column that sums up its cards (the total of a number);
    - `imagens_da_capa`: dotted path of a function that receives the organization and flow links and yields
      `(vinculo, address)` pairs, for a picture on top of the card faces;
    - `preparar_tarefas`: dotted path of a function that receives a list of tasks and sets on them, in one go, what
      the module's `tarefa` panel shows, so a list of tasks does not cost a query per task;
    - `exportar_fluxo`: dotted path of a function that receives a flow and returns the module's setup of it (custom
      fields, automations...), ready for JSON, with columns referred to by their position and no ids of people or
      other flows; flow templates and use kits keep it;
    - `importar_fluxo`: dotted path of a function that receives a new flow, what `exportar_fluxo` gave and who is
      doing it, and sets the flow up with it, leaving out what does not fit;
    - `destinos_de_importacao`: dotted path of a function that receives a flow (None for one still to be created) and
      the `Membro` importing cards, and returns what the module can take from the columns of their file, as
      `modulos.importacao.Destino` objects that know how to save it (custom fields);
    - `importador`: dotted path of a `modulos.importacao.Importador`, for the import module to bring from files what
      belongs to this one, besides cards (contacts);
    - `respostas_de_formulario`: dotted path of a `modulos.respostas.ReceptorDeRespostas`, for what the module does with
      the answers of the forms, besides the card (the contact who answered, custom fields, files);
    - `acoes_de_automacao`: dotted paths, in a tuple, of `modulos.automacao.AcaoDeAutomacao`s, something the module can do for a rule
      of the automations (fill in custom fields, email the contacts);
    - `busca`: dotted path of a function that receives the `Membro` searching, the text and the most results to show,
      and yields what the module found as `modulos.busca.Grupo`s (contacts, files), only what the member may see;
    - `copiar_card`: dotted path of a function that receives a card, the copy just made of it, the `Membro` copying and
      `prazos=` (whether dates are copied too), and copies what the module keeps about the card that makes sense in
      another one (custom fields, contacts), leaving out what the member may not see;
    - `avisos`: what the module tells people about (`Aviso`); it sends the core's `aviso` signal, and the
      notifications module, when on, emails the people who want it;
    - `urls_gerais`: path of a URL module for pages outside any organization, mounted at `/<codigo>/` with the
      namespace `<codigo>-geral`;
    - `entradas`: dotted path of a function that receives the request of the sign-in page and yields `(title, url)`
      pairs, other ways to sign in that show under the password form;
    - `conferir_entrada`: dotted path of a function that receives the request and the `Membro` making it, on every
      page of an organization that has the module on; a response it returns (a redirect to sign in another way) takes
      the page's place, None lets the page through;
    - `dados_pessoais`: dotted path of a function that receives a person and the ids of the organizations they are
      in, and returns what the module keeps about that person, ready for JSON; it goes into the person's data export
      (LGPD, GDPR) whether the module is on or not, since the data stays when it is off.
    """

    codigo: str
    titulo: str
    descricao: str = ""
    menu: tuple[ItemDeMenu, ...] = ()
    paineis: dict[str, str] = field(default_factory=dict, hash=False)
    urls: str | None = None
    permissoes: tuple[Permissao, ...] = ()
    ligado_por_padrao: bool = True
    requer: tuple[str, ...] = ()
    por_fluxo: bool = False
    periodicas: tuple[str, ...] = ()
    sinais_de_cor: str | None = None
    detalhes_da_capa: str | None = None
    resumos_das_colunas: str | None = None
    imagens_da_capa: str | None = None
    preparar_tarefas: str | None = None
    exportar_fluxo: str | None = None
    importar_fluxo: str | None = None
    destinos_de_importacao: str | None = None
    importador: str | None = None
    respostas_de_formulario: str | None = None
    acoes_de_automacao: tuple[str, ...] = ()
    busca: str | None = None
    copiar_card: str | None = None
    avisos: tuple[Aviso, ...] = ()
    urls_gerais: str | None = None
    entradas: str | None = None
    conferir_entrada: str | None = None
    dados_pessoais: str | None = None

    @property
    def titulos_requeridos(self):
        """The names of the modules it builds on, for the settings page."""
        return ", ".join(str(obter(codigo).titulo) for codigo in self.requer if obter(codigo))


def instalados():
    """The installation's modules, in the order of INSTALLED_APPS."""
    return [config.modulo for config in apps.get_app_configs() if isinstance(getattr(config, "modulo", None), Modulo)]


def obter(codigo):
    return next((modulo for modulo in instalados() if modulo.codigo == codigo), None)


def disponiveis(organizacao):
    """The installed modules the organization may use: those of its plan, or all of them when it has no plan."""
    return [modulo for modulo in instalados() if _disponivel(organizacao, modulo)]


def ligado(organizacao, codigo):
    """Whether the module is installed, in the organization's plan and turned on by it, and so are the modules it
    builds on."""
    for necessario in (codigo, *requisitos(codigo)):
        modulo = obter(necessario)
        if modulo is None or not _disponivel(organizacao, modulo) or not _ligado(organizacao, modulo):
            return False
    return True


def ligados(organizacao):
    """The modules turned on in the organization."""
    return [modulo for modulo in disponiveis(organizacao) if ligado(organizacao, modulo.codigo)]


def requisitos(codigo):
    """The codes of the modules this one builds on, directly or through others."""
    modulo, vistos = obter(codigo), set()
    pendentes = list(modulo.requer) if modulo else []
    while pendentes:
        outro = pendentes.pop()
        if outro not in vistos:
            vistos.add(outro)
            pendentes.extend(obter(outro).requer if obter(outro) else ())
    return vistos


def ligados_no_fluxo(fluxo):
    """The modules turned on in the flow's organization and not turned off in this flow."""
    return [modulo for modulo in ligados(fluxo.organizacao) if modulo.codigo not in (fluxo.modulos_desligados or [])]


def _disponivel(organizacao, modulo):
    plano = organizacao.plano
    return plano is None or modulo.codigo in plano.modulos


def _ligado(organizacao, modulo):
    return bool(organizacao.estado_dos_modulos.get(modulo.codigo, modulo.ligado_por_padrao))


def ligado_no_fluxo(fluxo, codigo):
    """Whether the module is on in the flow's organization and not turned off in this flow."""
    return codigo not in (fluxo.modulos_desligados or []) and ligado(fluxo.organizacao, codigo)


def fluxos_com_o_modulo_desligado(codigo, fluxos):
    """Of these flow ids, the ones where the module is turned off."""
    Fluxo = apps.get_model("trabalho", "Fluxo")
    return set(Fluxo.objects.filter(pk__in=fluxos, modulos_desligados__contains=[codigo]).values_list("pk", flat=True))


def _nos_fluxos_ligados(modulo, vinculos):
    """The flow links whose flow does not have the module turned off."""
    if not modulo.por_fluxo:
        return vinculos
    desligados = fluxos_com_o_modulo_desligado(modulo.codigo, {vinculo.fluxo_id for vinculo in vinculos})
    return [vinculo for vinculo in vinculos if vinculo.fluxo_id not in desligados]


def buscar_nos_modulos(membro, texto, limite):
    """What the organization's modules find for this text, as `modulos.busca.Grupo`s."""
    for modulo in ligados(membro.organizacao):
        if modulo.busca:
            yield from import_string(modulo.busca)(membro, texto, limite)


def sinais_de_cor(organizacao, vinculos):
    """The color signals the organization's modules give these flow links, as `(vinculo, SinalDeCor)` pairs."""
    for modulo in ligados(organizacao):
        if modulo.sinais_de_cor:
            vinculos_do_modulo = _nos_fluxos_ligados(modulo, vinculos)
            if vinculos_do_modulo:
                yield from import_string(modulo.sinais_de_cor)(vinculos_do_modulo)


def detalhes_da_capa(organizacao, vinculos):
    """The lines the organization's modules add to these card faces, as `(vinculo, Detalhe)` pairs."""
    for modulo in ligados(organizacao):
        if modulo.detalhes_da_capa:
            vinculos_do_modulo = _nos_fluxos_ligados(modulo, vinculos)
            if vinculos_do_modulo:
                yield from import_string(modulo.detalhes_da_capa)(vinculos_do_modulo)


def resumos_das_colunas(fluxo, vinculos):
    """What the modules on in the flow say of all the cards of each column, as {column id: [Detalhe, ...]}. `vinculos`
    is the query of the links on the board."""
    resumos = {}
    for modulo in ligados_no_fluxo(fluxo):
        if modulo.resumos_das_colunas:
            for coluna, detalhe in import_string(modulo.resumos_das_colunas)(fluxo, vinculos):
                resumos.setdefault(coluna, []).append(detalhe)
    return resumos


def imagens_da_capa(organizacao, vinculos):
    """The pictures the organization's modules put on these card faces, as `(vinculo, address)` pairs."""
    for modulo in ligados(organizacao):
        if modulo.imagens_da_capa:
            vinculos_do_modulo = _nos_fluxos_ligados(modulo, vinculos)
            if vinculos_do_modulo:
                yield from import_string(modulo.imagens_da_capa)(organizacao, vinculos_do_modulo)


def preparar_tarefas(organizacao, tarefas):
    """Loads what a list of tasks shows of each one: its tags, and what the organization's modules put in their task
    panels. Returns the tasks as a list."""
    tarefas = list(tarefas)
    if organizacao.recursos["tags_em_tarefas"]:
        prefetch_related_objects(tarefas, "tags")
    for modulo in ligados(organizacao):
        if modulo.preparar_tarefas and tarefas:
            import_string(modulo.preparar_tarefas)(tarefas)
    return tarefas


def exportar_fluxo(organizacao, fluxo):
    """The setup the organization's modules keep for the flow, by module code (only the modules that have some)."""
    dados = {}
    for modulo in ligados(organizacao):
        if modulo.exportar_fluxo:
            parte = import_string(modulo.exportar_fluxo)(fluxo)
            if parte:
                dados[modulo.codigo] = parte
    return dados


def importar_fluxo(organizacao, fluxo, dados, por=None):
    """Sets up the new flow with what `exportar_fluxo` gave, module by module. Returns the codes of the modules whose
    part was left out because they are not installed or not on in the organization."""
    deixados = []
    # the ones that give the automations something to do go first, so the rules find what they name (a custom field)
    partes = sorted((dados or {}).items(), key=lambda parte: not getattr(obter(parte[0]), "acoes_de_automacao", ()))
    for codigo, parte in partes:
        modulo = obter(codigo)
        if modulo is None or not modulo.importar_fluxo or not ligado(organizacao, codigo):
            deixados.append(codigo)
            continue
        import_string(modulo.importar_fluxo)(fluxo, parte, por)
    return deixados


def destinos_de_importacao(organizacao, fluxo, membro):
    """What the organization's modules can take from the columns of a file of cards, as (module, destinations) pairs.
    `fluxo` is None when the import will create it."""
    for modulo in ligados_no_fluxo(fluxo) if fluxo is not None else ligados(organizacao):
        if modulo.destinos_de_importacao:
            yield modulo, list(import_string(modulo.destinos_de_importacao)(fluxo, membro))


def importadores(membro):
    """What the member may bring from files besides cards, as {module code: `modulos.importacao.Importador`}."""
    feitos = {}
    for modulo in ligados(membro.organizacao):
        if modulo.importador and (importador := import_string(modulo.importador)).pode(membro):
            feitos[modulo.codigo] = importador
    return feitos


def receptores_de_respostas(organizacao, fluxo):
    """What the modules do with the answers of a form that fills the flow, as (module, ReceptorDeRespostas) pairs.
    `fluxo` is None for a form without a column yet."""
    for modulo in ligados_no_fluxo(fluxo) if fluxo is not None else ligados(organizacao):
        if modulo.respostas_de_formulario:
            yield modulo, import_string(modulo.respostas_de_formulario)


def acoes_de_automacao(fluxo):
    """What the modules on in the flow can do for its automations, as {code: AcaoDeAutomacao}. The code is the module's
    or, for an action with a code of its own, both: "contatos.ligar"."""
    acoes = {}
    for modulo in ligados_no_fluxo(fluxo):
        for caminho in modulo.acoes_de_automacao:
            acao = import_string(caminho)
            acoes[f"{modulo.codigo}.{acao.codigo}" if acao.codigo else modulo.codigo] = acao
    return acoes


def modulo_da_acao(codigo):
    """The module an action's code belongs to, or None when it is not installed."""
    return obter(codigo.partition(".")[0])


def copiar_card(card, copia, membro, *, prazos=False):
    """Lets the organization's modules copy what they keep about the card to its copy."""
    for modulo in ligados(membro.organizacao):
        if modulo.copiar_card:
            import_string(modulo.copiar_card)(card, copia, membro, prazos=prazos)


def entradas(request):
    """The other ways to sign in the installed modules offer on the sign-in page, as `(title, url)` pairs."""
    for modulo in instalados():
        if modulo.entradas:
            yield from import_string(modulo.entradas)(request)


def conferir_entrada(request, membro):
    """The response of the first of the organization's modules that does not let this session in, or None."""
    for modulo in ligados(membro.organizacao):
        if modulo.conferir_entrada:
            resposta = import_string(modulo.conferir_entrada)(request, membro)
            if resposta is not None:
                return resposta
    return None


def dados_pessoais(usuario, organizacoes):
    """What the installed modules keep about the person in these organizations, by module code (only the modules
    that keep something)."""
    dados = {}
    for modulo in instalados():
        if modulo.dados_pessoais:
            parte = import_string(modulo.dados_pessoais)(usuario, organizacoes)
            if parte:
                dados[modulo.codigo] = parte
    return dados
