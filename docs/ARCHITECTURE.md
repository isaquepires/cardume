# Cardume's architecture

Cardume is an open-source (AGPL-3.0) platform for managing a team's work in **flows**. The unit of work is the **card**, which can be in **several flows at once**: the same project can move through the sales, production and billing flows, each in its own column, with no copies.

This document describes the concepts, the architecture decisions and the roadmap. The features and the way the screens are arranged (a side menu with the flows, a board of columns, people and dates on the card faces) are inspired by what already exists in the workflow management market; the code, the texts, the names, the logo, the icons and the color palette are the project's own.

## Principles

- **Self-hostable:** runs on Python and PostgreSQL, with no paid service required. Optional features (email, file storage, social login) use open standards (SMTP, S3, OIDC).
- **A modular monolith:** a single Django project, with one app per area of the domain. Simpler to install, test and maintain than several services.
- **Modules on top of a small core:** everything beyond the core (automations, contacts, forms, files, reports, time tracking, the client portal...) is a module that an installation can leave out and each organization can turn off. The core never depends on a module. See [Modules](#modules).
- **Configurable for each use, simply:** what makes Cardume fit a kind of work (which modules are on, in the organization or in each flow, which core features show, the words for cards and flows, the flows' columns, custom fields, automations and color signals) can be set at once with a use kit, copied with a flow template and adjusted afterwards like anything else. See [Use kits](#use-kits) and [Modules](#modules).
- **White-label:** the product's name, colors and logo come from configuration, for the whole installation and for each organization. See [Brand and white-label](#brand-and-white-label).
- **Every state change goes through a service:** the pages, the API and the automations call the same functions in `servicos.py`, which validate, write the event to the timeline and notify whoever needs to react.
- **Minimal data (LGPD, Brazil's data protection law):** the system keeps only what the work needs; no third-party tracking.
- **Portuguese first, translatable:** the domain and the source texts of the interface are in Brazilian Portuguese; Django's i18n translates the interface (English today), and Portuguese stays the fallback.

## Glossary

The code names the domain in Portuguese. These are the words you will meet most often.

| Portuguese | English | Where |
|---|---|---|
| `organizacoes`, `Organizacao`, `Membro` | organizations, organization, member | `organizacoes/` |
| `contas`, `Usuario` | accounts, user | `contas/` |
| `Papel`: `admin`, `membro`, `convidado` | role: admin, member, guest | `organizacoes/models.py` |
| `trabalho` | work (the core of the domain) | `trabalho/` |
| `Fluxo` | flow (a kanban board) | `trabalho/models.py` |
| `Coluna` | column (a stage of a flow) | `trabalho/models.py` |
| `Vinculo` | flow link (a card's place in one flow) | `trabalho/models.py` |
| `Tarefa` | task | `trabalho/models.py` |
| `Evento` | timeline event | `trabalho/models.py` |
| `servicos` | services (the only code that changes state) | `servicos.py` |
| `sinais` | domain signals | `trabalho/sinais.py` |
| `acesso`, `com_organizacao` | access, "with organization" (the access decorator) | `organizacoes/acesso.py` |
| `visiveis_para(membro)` | visible to (member) | querysets in `models.py` |
| `lider`, `equipe`, `prazo` | lead, team, due date | `Card` |
| `quadro`, `raia`, `capa` | board, lane, card face (the card as shown on the board) | views, templates and CSS |
| `lista`, `lote`, `ordem` | list (the flow as a table), bulk (actions on marked cards), sort order | views and templates |
| `painel`, `busca`, `achado`, `trecho` | dashboard, search, a result, the piece of text that matched | views, `modulos/busca.py` |
| `entrada`, `andamento`, `finalizado` | intake, in progress, done (column types) | `Coluna.Tipo` |
| `criar`, `mover`, `vincular`, `concluir`, `comentar` | create, move, link, complete, comment | service function names |
| `modulos`, `Modulo`, `ligado`, `paineis` | modules, module, turned on, panels | `modulos/` |
| `trabalhador` | worker (runs the modules' periodic work) | `manage.py trabalhador` |
| `automacoes`, `Automacao`, `Execucao` | automations, automation (a rule), run | `automacoes/` |
| `gatilho`, `atraso`, `condicoes`, `acoes` | trigger, delay, conditions, actions | `Automacao` |
| `motor` | engine (what runs the automations) | `automacoes/motor.py` |
| `SinalDeCor`, `amarelo`, `vermelho`, `pintar` | color signal, yellow, red, paint (give card faces their colors) | `modulos/registro.py`, `trabalho/cores.py` |
| `sinalizacao`, `Configuracao`, `parado` | color signals (the module), settings, idle | `sinalizacao/` |
| `menu`, `grupos_de_fluxos`, `categoria`, `favoritar` | menu, groups of flows, category, add to the favorites | `trabalho/menu.py`, `templates/_menu.html` |
| `Detalhe`, `capas` | detail (a line a module adds to a card face), card faces | `modulos/registro.py`, `trabalho/capas.py` |
| `campos`, `Campo`, `Opcao`, `Valor`, `no_quadro` | custom fields, field, choice, value, show on the board | `campos/`, `modulos/campos/` |
| `agenda`, `Compromisso`, `Assinatura`, `participantes`, `dia_inteiro` | calendar, event, subscription (the secret address), participants, all day | `agenda/` |
| `notificacoes`, `Notificacao`, `Preferencia`, `aviso`, `Aviso` | notifications, notification, preference, notice (the signal), notice (what a module declares) | `notificacoes/`, `trabalho/sinais.py`, `modulos/registro.py` |
| `mencoes`, `mencionados` | mentions (names called with an @ in a comment), who they call | `trabalho/mencoes.py` |
| `textos`, `formatar` | what people write, shown with links and simple formatting | `trabalho/textos.py` |
| `convite`, `Convite` | invitation | `organizacoes/` |
| `idioma` | language | `contas/` |
| `arquivos`, `Arquivo`, `Conteudo`, `cota` | files, file, contents, quota | `arquivos/` |
| `formularios`, `Formulario`, `Pergunta`, `Resposta`, `responder` | forms, form, question, answer, answer (the public page) | `formularios/` |
| `destino`, `Lugares`, `ReceptorDeRespostas`, `ARQUIVO` | where an answer also goes, the places a form's answers may go, a module that takes answers, the question that takes files | `formularios/lugares.py`, `modulos/respostas.py` |
| `hora`, `venceu`, `tarefas_vencidas` | the time a task is due, whether it is past due, the same as a query | `trabalho/models.py` |
| `contatos`, `Contato`, `GrupoDeContatos`, `empresa`, `cargo` | contacts, contact, contact group, company, job title | `contatos/` |
| `Mensagem`, `direcao`: `enviada`, `recebida` | an email of a card with its contacts, direction: sent, received | `contatos/models.py` |
| `atendimento`, `Caixa`, `chave`, `receber`, `buscar_emails` | service inbox, an organization's inbox, the key in its address, take in an email, read the mailbox | `atendimento/` |
| `modelos`, `Modelo`, `embutidos`, `usar` | flow templates, a template, built-in (the ones that come with Cardume), use | `modelos/` |
| `GrupoPronto`, `guardar` | a ready-made group of tasks, keep | `modelos/grupos.py` |
| `AcaoDeAutomacao`, `fazer`, `nota` | something a module does for the automations, do, a note of a run | `modulos/automacao.py` |
| `kits`, `Kit`, `aplicar`, `desligar_outros` | use kits, a kit, apply, turn off the others | `modelos/kits.py` |
| `exportar_fluxo`, `importar_fluxo` | export, import a flow's setup | `modulos/registro.py` |
| `relatorios`, `metricas`, `graficos`, `Passagem`, `Estadia`, `vazao` | reports, metrics, charts, stay (a card's time in a flow), stay in a column, throughput | `relatorios/` |
| `terminou`, `em aberto`, `previsto` | finished, open (not finished yet), expected (time) | `relatorios/` |
| `planilhas`, `Planilha`, `planilha` | spreadsheets (the downloads, as CSV or Excel), a spreadsheet, a download view | `trabalho/planilhas.py` |
| `marco`, `transformar_em_card`, `lote_de_tarefas` | (delivery) milestone, turn (a task) into a card, bulk actions on tasks | `trabalho/` |
| `recursos`, `recursos_desligados` | (core) features, the ones turned off | `organizacoes/recursos.py` |
| `vocabulario`, `trocas` | vocabulary (the organization's words for card and flow), swaps | `organizacoes/vocabulario.py` |
| `versoes`, `Versao`, `historico`, `restaurar` | description versions, a saved text, history, bring back | `versoes/` |
| `indicadores`, `Painel`, `Indicador`, `calculo`, `dono`, `agrupar_por`, `vazao` | metrics dashboards, a dashboard, a metric, computing it, a personal dashboard's owner, group by, throughput | `indicadores/` |
| `cronograma`, `Inicio`, `grafico`, `escala`, `sem_prazo` | Gantt view (a schedule), a card's planned start, the chart, the window's length, without a due date | `cronograma/` |
| `consultas`, `vinculos_visiveis`, `carregar` | queries: the links a member sees in a flow and loading the ones a page shows, shared by the flow's views | `trabalho/consultas.py` |
| `filtros`, `filtrar`, `aplicar`, `FiltroSalvo`, `consulta`, `compartilhado` | filters (of the flow's views and of the cards page), filter a flow's links, apply them, a saved filter, its query string, shown to everyone | `trabalho/filtros.py` |
| `Equipe`, `equipes`, `equipe_inteira`, `DA_EQUIPE` | team (people of the organization together under a name), a flow's teams, a whole team (joining a card), what marks a team among people in a filter | `organizacoes/models.py`, `trabalho/` |
| `aguardando`, `em aberto`, `ABERTOS` | waiting (for someone), open: active or waiting | `trabalho/status.py` |
| `horas`, `Registro`, `Cronometro`, `Previsao`, `folha` | time tracking, a time entry, timer, a card's expected hours, timesheet | `horas/` |
| `recorrencia`, `Recorrencia`, `repetir`, `anterior` | recurring tasks, a task's repeat rule, repeat, previous occurrence | `recorrencia/` |
| `api`, `ChaveDeApi`, `chave`, `prefixo`, `resumo`, `somente_leitura`, `revogar` | the REST API, an API key, key, the key's first characters, its hash, read-only, revoke | `api/` |
| `resultados`, `pagina`, `por_pagina`, `proxima`, `anterior`, `atualizados_desde`, `eu`, `nenhum` | results, page, page size, next, previous, changed since, me, nobody (the API's parameters and answers) | `api/` |
| `webhooks`, `Webhook`, `Entrega`, `segredo`, `assinatura`, `tentativa`, `destino` | webhooks, a webhook, a delivery, the webhook's secret, the signature, an attempt, where a webhook points | `webhooks/` |
| `sso`, `ContaDaEmpresa`, `Dominio`, `Vinculo`, `emissor`, `cliente`, `pedido`, `metadados`, `entrar`, `retorno`, `obrigatoria`, `entrada_automatica` | company sign-in, the organization's provider, an email domain, a person's link to their account there, issuer, client, a sign-in under way, (SAML) metadata, sign in, the return address, required, joining without an invitation | `sso/` |
| `diretorio`, `Diretorio`, `Pessoa`, `Grupo`, `chave`, `operacoes`, `acesso_pelo_grupo` | company directory, an organization's connection to it, what it says about an account, one of its groups, key, a PATCH's operations, whether a group gave the person's profile | `diretorio/` |
| `whatsapp`, `Conta`, `Conversa`, `Mensagem`, `janela_ate`, `esperando_resposta`, `situacao`, `prontos`, `avisos`, `midia`, `grafo` | WhatsApp, an organization's number, a conversation with a person, a message, until when the 24 hours last, waiting for an answer, what became of a message, Meta's approved templates, what Meta tells, a photo, audio or document, Meta's Graph API | `whatsapp/` |
| `portal`, `Portal`, `Acesso`, `Entrada`, `Publicacao`, `Recado`, `Novidade`, `assunto`, `etapa`, `pedido` | client portal, an organization's portal, a contact's access, a one-time link to sign in, what a card shows there, a message, something to tell a contact by email, a card as the contact sees it, stage, request | `portal/` |
| `aplicativo`, `Aplicativo`, `manifesto`, `icone`, `mascara`, `chave`, `trabalhador.js` | installable app, an organization's choices for it, web app manifest, icon, the version phones may crop, the signed part of its addresses, service worker | `aplicativo/` |
| `aovivo`, `FluxoMudou`, `CardMudou`, `anotar`, `mudou`, `assunto`, `data-ao-vivo` | live updates, when a flow or a card last changed, note a change, whether it changed, what a page shows, the mark on the regions that update | `aovivo/` |
| `importacao`, `Importacao`, `Tabela`, `Plano`, `destino`, `rascunho`, `conferir`, `desfazer` | import, an imported file, its table, what the import will do, where a column of the file goes, draft, check, undo | `importacao/` |
| `Importador`, `Previa`, `Opcao`, `criados`, `outros` | importer (of something besides cards), preview, a choice about the whole file, what it created, others | `modulos/importacao.py`, `importacao/outros.py` |
| `Leitor`, `NaoEntendido`, `lote`, `cards_sem_uso` | reader (of a file's cells), not understood, batch (cards created together), the ones nobody has used since | `modulos/importacao.py`, `trabalho/servicos.py` |
| `conta_retomada` | account taken back (by the person its email belongs to) | `contas/sinais.py` |
| `rede`, `Saida`, `abridor`, `verificar` | network, the way out (calls to addresses people typed), opener, check | `modulos/rede.py` |

## Concepts

| Concept | What it is |
|---|---|
| Organization | The workspace of a company or team. All data belongs to an organization. |
| Member | A person in an organization, with an access profile: admin, member, guest or a custom one. |
| Plan | A set of modules that whoever runs the installation offers organizations. An organization on a plan can only turn on its modules; one without a plan can use them all. |
| Flow | A board of columns (kanban). It can be public within the organization or private (only the flow's members see it), and has a color and, if wanted, a category, which place it in the [side menu](#side-menu). It can also be seen as a list: a table sortable by column, with the board's filters, where marked cards can be moved, tagged, given a lead or a status at once (each through the same service as one card, so every change reaches the timeline and the automations). |
| Column | A stage of the flow. It has a type (intake, in progress or done), a WIP limit and an expected time for a card to stay. It may take no cards by hand (`sem_entrada_a_mao`): then only what comes without an author, or from a form or an import, puts one in it, and the services refuse everyone else, so the board, the card's page, the bulk actions and the API all follow the same rule. People still put its cards in order and take them out. It may have someone in charge (`responsavel`), whoever leads each card: they show at its top and are told when a card arrives. And it may have instructions (`instrucoes`), in the same simple formatting as comments, which open at its top and on the page of the cards that are in it. |
| Card | The work item: a project, client, ticket, request. It has a sequential number within the organization, description, lead, team, tags, due date, status (active, waiting, done, canceled), privacy (secret) and can have a parent card. A waiting card (`aguardando`) is as open as an active one (`Card.aberto`): it counts as open work and its due date still matters, but it is somebody else's turn, so it is never shown as standing still. `trabalho/status.py` gives the statuses an organization uses, as it can do without that one. It can be copied (`duplicar_card`), and deleted for good (`apagar_card`) by whoever has the permission or by its creator, while nobody else has done anything in it. |
| Flow link | A card's presence in a flow: which column it is in, at what position and since when. A card has at most one link per flow, and as many links as it likes in different flows. |
| Task | Something to do, with a description, assignee, due date, priority and tags, attached to a card or not. It can be private. Besides the day, it can have the time it is due (`hora`): it is late once that time passes (`Tarefa.venceu`, and `tarefas_vencidas()` for queries), shows in order of time on the lists and the calendar, and is an event at that time in the calendars that follow it. Whoever may manage tasks, and its creator, change it or delete it on its own page. On My tasks and on a card's page, several can be marked (`?lote=1`) and completed, reopened, deleted or given a due date, an assignee, a priority or a tag at once, each through the same service as a single task. A card's tasks can be put in named groups (`GrupoDeTarefas`), shown with their progress; deleting a group keeps its tasks. A card's task can be a delivery milestone (`marco`), an agreed delivery shown with a diamond on the card's summary, the calendar and the Gantt view. An open task that grew can become a card (`transformar_em_card`), a child of its own card if wanted; a private task, or one of a secret card, becomes a secret card. |
| Tag | A colored label of the organization, used on cards and tasks for filtering and, on cards, as a condition and action of automations. |
| Recurring task | A task that repeats every day, week, month or year: when it is completed, the next occurrence is created with the series' next due date. See [Recurring tasks](#recurring-tasks). |
| Custom field | Something a flow keeps on its cards beyond the built-in fields, such as a proposal's value: text, number, date, one or several choices from a list, yes or no, a link or a person. See [Custom fields](#custom-fields). |
| Color signal | A color on a card's face on the board: yellow asks for attention, red for action, with the reason written on the card. See [Color signals](#color-signals). |
| Flow template | A ready-made flow to start from: columns (with types, WIP limits and expected times), a description and the modules' setup of it (custom fields, automations, color signal limits); built in, or saved by the organization from one of its flows. See [Flow templates](#flow-templates). |
| Use kit | One choice that sets an organization up for a kind of work: it turns on the modules that work needs and creates its tags and flows from templates. See [Use kits](#use-kits). |
| Description version | A saved text of a card's description: each change keeps one, and an older one can be brought back. See [Description versions](#description-versions). |
| Event | One line in the card's timeline: creation, comment, move, link, status change, completed task, edit. It is also the basis for the reports. Comments are the only lines that change: their author can edit them (the line then says so) or delete them, and admins can delete any; a line stays saying who deleted a comment, without its text. |
| Contact | A client, supplier or partner, a person or a company, in groups and linked to cards; its page gathers all their cards and their latest timeline lines. See [Contacts](#contacts). |
| Automation | A rule attached to a column: when a card enters it, leaves it or has all its tasks done, after a delay, if the conditions hold, it runs actions. Each run is kept for 90 days. See [Automations](#automations). |
| Event | Something with a date and time (a meeting, a shoot), of a card or of the team, with participants; it can be private. See [Calendar](#calendar). |
| Form | A page with questions, public or for members only, whose answers become cards in a column of a flow. See [Forms](#forms). |
| Service inbox | Where conversations with contacts arrive, by email and WhatsApp. Each new one becomes a card, and the team answers from it. See [Service inbox](#service-inbox) and [WhatsApp](#whatsapp). |
| Access profile | What a member may do. Admin, member and guest are built in; admins create custom profiles by ticking permissions, and modules declare their own permissions. |
| Audit log | The organization's record of who changed its people, profiles, settings, flows and tags, and when, beyond each card's timeline. Only admins read it. |
| Client portal | An area where contacts (clients) follow the cards published to them, talk to the team about each one and make requests. See [Client portal](#client-portal). |

## Layers

```
browser (HTML + HTMX)          mobile app / integrations
        │                                   │
   HTML views (Django)               REST API (api)
        └───────────────┬───────────────────┘
                 services (rules)
                        │  write an Evento and fire domain signals (after commit)
        ┌───────────────┼───────────────┬──────────────┐
   automations      webhooks       notifications     reports
   (automacoes)     (webhooks)     (notificacoes)    (read the Eventos)
                        │
                 models (PostgreSQL)
```

- **Models** (`models.py`): data and reusable queries, such as `Fluxo.objects.visiveis_para(membro)` and `Card.objects.visiveis_para(membro)`.
- **Services** (`servicos.py`): the only functions that change the state of the work (`criar_card`, `mover_card`, `vincular_card`, `comentar`...). Each one runs in a transaction, writes an `Evento` and, after the commit, fires a signal from `sinais.py` (`card_entrou_na_coluna`, `tarefa_concluida`...). That way the automations and webhooks of the next phases only need to listen to the signals, without touching the pages.
- **Views:** take the request, resolve the organization and the role (`organizacoes/acesso.py`), call services and return HTML; the API's views (`api/v1.py`) do the same from a key (`api/acesso.py`) and return JSON. The dynamic parts use HTMX (adding a card without reloading, completing a task) and a small hand-written JavaScript file for drag and drop on the board.

## Modules

The **core** is what every installation has: organizations and people, flows, cards, tasks, tags and the timeline (the `contas`, `organizacoes` and `trabalho` apps, plus `modulos`, which runs the modules). Everything else is a **module**: a Django app that declares itself to the core and plugs into it at known points.

- **Declaring a module:** the app's `AppConfig` has a `modulo` attribute, a `modulos.Modulo` with a code (`contatos`), a title, a description, menu items, panels and the path of its URLs.
- **Installing:** the `MODULOS` environment variable lists the modules of the installation, by app path or by the name a Python package publishes in the `cardume.modulos` entry point group. A module outside `MODULOS` does not exist for that installation: no tables, no routes, nothing on screen. Empty, it means the modules that come with Cardume (`MODULOS_EMBUTIDOS` in `config/settings.py`, today `agenda`, `aovivo`, `api`, `aplicativo`, `arquivos`, `atendimento`, `automacoes`, `campos`, `contatos`, `cronograma`, `diretorio`, `formularios`, `horas`, `importacao`, `indicadores`, `modelos`, `notificacoes`, `portal`, `recorrencia`, `relatorios`, `sinalizacao`, `sso`, `versoes`, `webhooks` and `whatsapp`); `nenhum` means the core alone. The CI runs the tests both ways.
- **Plans:** whoever runs the installation can create plans in the admin, each with the modules it includes, and put organizations on them, so a host can sell packages; billing stays out of the core. An organization without a plan can use every installed module, and the default plan, if one is marked, goes to new organizations. A plan in use cannot be deleted, and a module taken out of `MODULOS` stays in the plans for when it comes back.
- **Turning on and off per organization:** admins choose, among their plan's modules, which ones the organization uses, in its settings page; the others show as out of the plan. A module that is off, or out of the plan, disappears from the menu and the card page, and its pages answer 404; its data and the organization's choice stay, and come back with it.
- **Turning off in a single flow:** modules whose work belongs to flows (custom fields, automations, color signals; `Modulo.por_fluxo`) can also be turned off in one flow, from the "Modules in this flow" section of its settings, while staying on in the others (`Fluxo.modulos_desligados`). The core leaves that flow out of the module's card face hooks and its board panels, the module checks `modulos.registro.ligado_no_fluxo` in its own code (automations do not run there, fields do not show), and what the module keeps for the flow stays for when it comes back. The change goes to the audit log.
- **Core features an organization can turn off:** besides modules, some features of the core can be turned off by the organization's admins in **Settings** (`organizacoes/recursos.py`, `Organizacao.recursos_desligados`): the list view and bulk actions, teams, saved filters, the waiting status, one card in several flows, child cards, task groups, the time of day on tasks, bulk actions on tasks, tags on tasks, delivery milestones, turning a task into a card, private tasks and secret cards. A feature that is off leaves the screens, its pages answer 404 (`@com_organizacao(recurso=...)`), and modules leave out the matching actions (automations do not offer, and skip with a note, putting a card in another flow or creating a child card). What already exists stays as it was (a secret card stays secret, a group's tasks show without the group) and comes back with the feature. Changes go to the audit log. Code checks `organizacao.recursos["<code>"]`, templates `organizacao.recursos.<code>`.
- **Modules built on others:** a module may need another one (`Modulo.requer`; the service inbox needs contacts). It is only on where the other one is on too, choosing it in **Settings** turns the other one on, and the system checks refuse an installation that has it without the other one (`modulos.E006`).
- **Permissions:** a module declares what members may do in it (`permissoes`), and they show up in the access profiles beside the core's.
- **Plugging in:**
  - *routes:* the module's URLs are mounted under `/o/<slug>/<code>/`, and its views use `@com_organizacao(modulo="<code>")`, which answers 404 unless the module is in the plan and on;
  - *menu:* each menu item (`ItemDeMenu`) appears in the [side menu](#side-menu) for the organizations that have the module on, after the core's own (dashboard, flows, cards, my tasks), with the line drawing in its `icone`: the name of one in `modulos/icones.py`, or an SVG path of the module's own;
  - *panels:* templates the module renders in known places of the core's pages, through `{% paineis "<place>" %}`: `card` (the details under the card page's tasks, in two columns), `quadro` (the board's header), `visoes` (a way to see the flow, a tab beside Board and List: the Gantt view is one), `configurar_fluxo` (under the flow settings form), `novo_fluxo` (above the new flow form), `painel` (the top of the dashboard), `painel_colunas` (a block of its own in the dashboard's two columns), `configuracoes` (the settings' modules section), `topo` (beside the avatar, at the top of every page: the bell), `menu_da_conta` (links in the avatar menu), `tarefa` (each task in a list, on the card page, the dashboard and My tasks, and on its own page), `apagar_tarefa`, `virar_card` and `apagar_card` (where a task is deleted or becomes a card, and where a card is deleted, to say what of the module's goes with it) and `cabeca` (inside the `<head>` of every page of the organization, public ones included). A module's own pages may have places too, for the modules built on it: `contato` (the contact's page) and `atendimento` (the service inbox);
  - *signals:* the module listens to the domain signals (`trabalho/sinais.py`) and checks `modulos.ligado(organizacao, "<code>")` before acting. Receivers run in the context of the change that fired the signal, so `servicos.por_automacao` and similar context reach them;
  - *notices:* a module that has something to tell people (a calendar event they were added to) declares it in `Modulo.avisos` (`Aviso`: a code, a title for the person's settings and its sentence, untranslated) and sends the core's `aviso` signal; the notifications module, when on, tells whoever wants it. Neither module knows the other;
  - *color signals:* `Modulo.sinais_de_cor` is the path of a function that receives flow links and yields `(link, SinalDeCor)` pairs; the core asks it for the board and the card page (see [Color signals](#color-signals));
  - *card faces:* `Modulo.detalhes_da_capa`, like `sinais_de_cor`, yields `(link, Detalhe)` pairs: short lines ("Source: Referral") the card faces on the board show under the title. With `Detalhe.permissao`, only whoever has that permission sees the line (the names of a card's contacts, for one). `Modulo.imagens_da_capa` yields `(link, address)` pairs, for a picture on top of the card face;
  - *column totals:* `Modulo.resumos_das_colunas` receives a flow and the query of its links on the board, after the filters and what the member may see, and yields `(column id, Detalhe)` pairs: a line under the column's name that sums up all its cards, those the board has not loaded included (the custom fields add up a number). After a card is dragged the board asks the page for the new totals;
  - *the board's query:* a module's own view of a flow starts from the board's links and filters (`vinculos_visiveis` in `trabalho/consultas.py`, `filtrar` and `para_a_pagina` in `trabalho/filtros.py`), loads the ones it shows with `carregar` and paints them with `capas.preparar`, so it shows the same cards with the same signals (see [Flows with many cards](#flows-with-many-cards));
  - *tasks:* `Modulo.preparar_tarefas` loads in one go, for a list of tasks, what the module's `tarefa` panel shows; the views that list tasks call it through `modulos.registro.preparar_tarefas`;
  - *a card's copy:* `Modulo.copiar_card` copies to a card's copy what the module keeps that makes sense in another card (custom fields, contacts, planned hours), leaving out what the person copying may not see;
  - *search:* `Modulo.busca` finds what the module has for a text, only what the member may see, as groups of results for the organization's one search page (contacts, files and events do it; see [Search](#search));
  - *a flow's setup:* `Modulo.exportar_fluxo` gives the module's setup of a flow (custom fields, rules, limits) as JSON, with columns by position, tags by name and nothing that points to people or other flows (custom fields, automations, color signals and forms do it, a form getting a new address in the new flow); `Modulo.importar_fluxo` sets a new flow up with it, leaving out what does not fit. Flow templates and use kits go through `modulos.registro.exportar_fluxo` and `importar_fluxo`, so a module that is off, or not installed, simply has its part left out;
  - *imported files:* `Modulo.destinos_de_importacao` gives the places in the module where a column of an imported file may go, for a flow, each one a `modulos.importacao.Destino` that knows how to read a cell and how to save the column's values on many new cards at once (the custom fields give the flow's fields and a new one made from the column); the core's reader of cells (`modulos.importacao.Leitor`) understands dates, numbers, people and yes or no however they were written. `Modulo.importador` is for a module whose own things can come from a file, one per row: its `modulos.importacao.Importador` says where the columns may go, what the rows become and how to create and delete them, and the import module does the rest (the contacts do it);
  - *form answers:* `Modulo.respostas_de_formulario` is a `modulos.respostas.ReceptorDeRespostas`: the places in the module where the answer to a form's question may go, which types of question each one takes, and what to do with the answers once the card is created (contacts, custom fields and files have one);
  - *personal data:* `Modulo.dados_pessoais` returns what the module keeps about a person, which goes into their data export under the module's code (see [Personal data](#personal-data));
  - *timeline:* a module that keeps its own data about cards writes "changed <fields>" in the card's timeline with `servicos.registrar_edicao`, or a sentence of its own with `servicos.registrar_no_card` (a line of type `modulo` that keeps the sentence untranslated, with its values, and shows it in each reader's language);
  - *signing in:* `Modulo.entradas` yields other ways to sign in, as `(title, address)` pairs the sign-in page lists; `Modulo.conferir_entrada` is asked by `com_organizacao` each time a member opens a page of the organization, and may answer with a redirect (company sign-in does it where the company's account is required). `Modulo.urls_gerais` are routes outside any organization, mounted under `/<code>/`;
  - *calls to other servers:* an address that people type is called through `modulos.rede.Saida`, which refuses private networks and connects to the very address it checked;
  - *periodic work:* `Modulo.periodicas` lists functions the platform's worker (`manage.py trabalhador`, the `trabalhador` service in Docker Compose) calls every 30 seconds; a failing one is logged and stops none of the others;
  - *audit log:* `organizacoes.auditoria.registrar_acoes` adds the module's actions, with their labels and phrases, to the organization's audit log.
- **Rules:** a module may import the core; the core never imports a module, and a module only talks to another one through signals, except the modules it builds on (`requer`), whose code and data it may use. A module changes the core's data only through the core's services. The system checks reject two modules with the same code or a code that collides with a core route.

## Automations

The first module, `automacoes`, comes with Cardume and can be left out (`MODULOS`). People who may (`automacoes.configurar`, which members have by default) set it up per flow: the **Automations** link on the board, or the panel under the flow settings.

- **A rule** (`Automacao`) sits on a column and has:
  - a **trigger**: a card enters the column, leaves it (moved elsewhere in the flow or taken out of the flow), has all its tasks done while in it, or has one task done, any or the one with a given title. Private tasks do not set off the last one, since the rule would tell others about them;
  - a **delay**: none, or minutes, hours or days, counted around the clock or only in the organization's working hours (`HorarioDeTrabalho`, set by admins, Monday to Friday from 9 to 18 until then). In working time, days are working days, hours only pass while people are at work, and a rule without a delay waits for them to start (`automacoes/horario.py`). Holidays are not known to it;
  - **conditions**, all optional: the card's status, a tag it must have, a tag it must not have, no lead;
  - **actions**, at least one, run in this order: move to another column of the flow, put in another flow, change the status, add a tag, remove a tag, change the due date (N days from today or from the current one, or none), set the lead, add people to the team and remove them, make the card secret or visible again, create a task (for the card's lead, someone or nobody, due in N days), create a child card with the same lead, take the card out of the flow. What changes in the card itself goes in a single edit, and so in one line of its timeline. Between the child card and leaving the flow come the modules' own actions (below).
- **Runs** (`Execucao`): each trigger schedules a run. Without a delay it happens at once, after the change that triggered it is committed; with one, the worker carries it out when its time comes, if the card is still in the column (except for the leaving trigger) and the rule is still on. Conditions are checked when the run happens. A run is done, skipped (with the reason) or failed (with the error), and its notes are stored as codes, shown in the reader's language. The flow's automations page lists the latest runs on the cards the reader can see. Runs older than 90 days are deleted.
- **Acting:** the engine (`automacoes/motor.py`) calls the core's services with no author, inside `servicos.por_automacao(name)`, so every change reaches the timeline as "The automation <name>" and fires the signals as a person's change would. The actions of a run happen in a savepoint: a failure records the error and changes nothing, and never undoes what the person did.
- **Limits:** automations that trigger each other stop after 5 in a row, and a rule runs at most 20 times a day on the same card. A run keeps its place in the chain (`Execucao.profundidade`), so one left to the worker still counts; a rule with a delay starts a new chain.
- **What a rule may point to:** the columns of other flows, tags and people are chosen among what the person setting it up sees; the rule then acts as the system. A step whose column, tag or person no longer exists is skipped and noted in the run.
- **Audit:** creating, changing and deleting automations goes to the organization's audit log.
- **The modules' actions** (`Modulo.acoes_de_automacao`, each a `modulos.automacao.AcaoDeAutomacao`): a module says what it can do for a rule, with a form for the rule's page, the rule in words, the doing and how it travels in a flow template. The automations module names none of them: the page shows the ones on in the flow, and a rule keeps what it asks of each under `acoes["modulos"]`, by module code, or by module and action (`contatos.ligar`) when a module has more than one. With the module off, the rule keeps its part and skips it, with a note. An action may ask for a permission, so whoever may not send emails cannot make a rule send them, and saving a rule leaves alone what they may not change. An action that takes long (`no_trabalhador`) leaves the whole rule to the worker's next round, and runs after the others, so an email only goes when nothing else can fail. Today's:
  - *custom fields* fills in the flow's fields; a date is a number of days from the run, and a person may be the card's lead;
  - *contacts* sends one email to all the card's contacts who have an address, from the organization, with replies going to the service inbox or to the card's lead, and puts a chosen contact on the card, which the email of the same rule then reaches; that choice stays out of flow templates, being someone's personal data;
  - *client portal* writes to those who follow the card there, if it is there;
  - *flow templates* puts a ready-made group of tasks on the card, once.

  In the email and in the portal's message, words in braces (`{card}`, `{number}`, `{flow}`, `{column}`, `{due date}`, `{lead}`, or the Portuguese ones) turn into what the card has (`modulos.automacao.preencher`).

## Search

The box at the top of every page searches everything the person sees: the core's flows, cards and tasks (`trabalho/busca.py`) and what each module that is on finds (`Modulo.busca`), today contacts, files, events and the values of the cards' custom fields.

- **Words, not phrases:** each word has to be somewhere in the item, whole or in part, in any order and in any of its fields, without accents or case: "orcamento acme" finds the card "Fachada da Acme" whose description says "Orçamento". A phone number is found however it was written. `#12` goes straight to card 12.
- **How:** `modulos.busca.filtro(text, *fields)` turns each word into a regular expression that takes every letter with or without accents, so it needs no PostgreSQL extension and reads 10,000 cards with long descriptions in about a second. The cards page, the filters of the board and of the list, the contacts, the files and the API's `busca` use the same.
- **The page:** a group for each kind of thing, the ones whose name matches first, with the first 8 results of each and up to 100 of the one the person opens. What matched outside the name shows as a piece of the text.
- **Visibility:** each group starts from what the member may see (`visiveis_para`, the module's permission), so a private flow, a secret card or somebody else's private task shows neither as a result nor as where another result is.

## Filters

A flow's board, list and Gantt view, and the page of all the cards, share the same filters (`trabalho/filtros.py`): text, tag, lead (a person, "me" or nobody), status and due date, plus the flow on the page of all the cards.

- **In the address:** the filters live in the page's address, so a filtered view can be bookmarked or sent to someone. "Me" is kept as "me": each person who opens it sees their own cards. A value that makes no sense is left aside instead of giving an error.
- **Saved filters:** a name for a set of filters, in the place where it was saved: one flow, or the page of all the cards. It is the person's own, or everybody's when saved by someone who may set flows up. Only the filters are kept, in a fixed order, so the page knows when one is in use. Saving with a name that exists replaces it, and each place takes up to 30.
- **What a filter shows** still depends on who looks: it narrows the cards the person already sees, never adds one.
- An organization that does not use saved filters turns them off among the core features.

## Side menu

Inside an organization, every page has a menu on the left, in two parts: a rail with the pages (the core's, the modules' and, at the bottom, the organization's people and settings) and, beside it, the flows.

- **The flows' order** (`trabalho/menu.py`): the person's favorites first, then the others by category, in alphabetical order, and the ones without a category at the end. A favorite leaves its category, so each flow shows once. Archived flows stay out, and so do the private ones the person does not see, together with the categories only those have.
- **Category** (`Fluxo.categoria`) is a plain text with suggestions, not a table: a category exists while a flow uses it. The forms keep the spelling of one that already exists ("finance" typed where there is "Finance").
- **Color** (`Fluxo.cor`): one of the tags' colors. A new flow gets the least used one, so neighbors tend to differ; it can be changed in the flow's settings.
- **Favorites** (`Fluxo.favoritado_por`) belong to each person, who marks a flow with the star on its board or on the flows page. They are part of the data a person can download.
- **Closing it:** a button beside the logo hides the list of flows, and each group closes on its own. The first is remembered in a cookie (`menu`), so the page already comes without the list; the closed groups, in the browser's storage.
- **On a phone** the whole menu is a drawer, opened by the button at the top (the browser's own `popover`, so Esc and a tap outside close it).
- Pages outside an organization, the public ones and the client portal have no side menu: they leave the `menu` block of `templates/base.html` empty.

## Dashboard

The first page of an organization answers "what needs me now": the person's overdue tasks and today's, side by side at the top with their totals, then their next tasks, the active cards they lead or are on the team of (each with the flows and columns it is in) and the modules' blocks, such as the calendar and the hours. The flows are not there, since the [side menu](#side-menu) has them on every page; an organization with none yet sees how to start instead.

- Each list shows up to 8 tasks (`TAREFAS_NO_PAINEL`), and the rest are one link away, in My tasks. The number of queries does not grow with the tasks.
- The modules' blocks fill the two columns as they do on the [card page](#card-page).

## Card page

The page has three parts: the card itself (its people, due date, status, flows, description and tasks), its conversation and its details (child cards, the modules' panels, copying and deleting).

- **The conversation** is the card's timeline with the comment box on top. On a large screen it is a column of its own at the right, always in view, that scrolls by itself, so people comment while looking at the tasks. On a small one it comes after the tasks, before the details, which is also its place in the document.
- **Comments only:** a checkbox leaves out the lines the system writes. It is all CSS (`:has`), so it lasts while the page is open and the server always sends everything.
- **The modules' panels** fill two columns. Each module keeps its column even when its panel has nothing to show (`{% lista_de_paineis "card" %}`), so [live updates](#live-updates) never move a panel someone is typing in.

## Color signals

A card face on the board turns yellow when the card asks for attention and red when it asks for action, and the reason is written on it ("Due tomorrow", "Idle for 8 days"). Only active cards get signals.

- **The core's own** (`trabalho/cores.py`): an overdue card is red, and a card over its column's expected time is yellow. They work with the core alone.
- **The modules' signals:** a module adds its own through `Modulo.sinais_de_cor`. Each signal has a key that says what it is about (`prazo`, `coluna`, `parado`...), a color, a short text and an explanation shown when the pointer rests on it. `cores.pintar` gathers the core's signals and those of the modules the organization has on, keeps the strongest of each key, puts the `prazo` one in place of the due date and gives the card face the strongest color.
- **The `sinalizacao` module** comes with Cardume and can be left out (`MODULOS`). Its signals:
  - *due date coming:* yellow when the due date is near (by default, 2 days or less);
  - *idle card:* yellow, then red, after some days with nothing new in the card's timeline (by default, 3 and 7). It does not apply to cards in done columns;
  - *time in the column:* red when the card stays far over the column's expected time (by default, twice as long).
- **Settings:** each flow sets its limits on its own page, reached from the panel under the flow settings, by whoever may configure flows (`fluxos.configurar`); an empty field turns that signal off, and every change goes to the audit log. A flow that never changed them uses the defaults.
- **On the card page** the module lists the card's signals in the flows the reader sees, naming the flows when a signal does not apply to all of them.

## Custom fields

Each flow can keep on its cards what its work needs beyond the built-in fields: the Sales flow a proposal's value and the lead's source, the Production flow the link to the files. The `campos` module comes with Cardume and can be left out (`MODULOS`).

- **A field** (`Campo`) belongs to a flow and has a name, a type and a position. The types: short text, long text, number, date, one choice from a list, several choices from a list, yes or no, link and a person in the organization. List fields keep their choices (`Opcao`): renaming a choice keeps it on the cards, deleting one takes it off them. A field's type cannot change once cards have values for it.
- **Values** (`Valor`): one row per card and field, with the column of the field's type; an empty value has no row. A card shows the fields of every flow it is in that the reader sees, grouped by flow when there is more than one, and whoever may edit the card (`cards.editar`) fills them on the card page. Each save writes "changed <fields>" in the card's timeline.
- **On the board:** the fields marked "show on the board" appear on the card faces, under the tags, as short lines (long texts are cut and links show their site). A number field can also be added up (`somar`): the total of each column's cards shows at its top, counting the ones the reader sees and the filters let through.
- **Settings:** each flow's fields are on their own page, reached from the panel under the flow settings, for whoever may configure flows (`fluxos.configurar`); creating, changing and deleting fields goes to the audit log. Deleting a field deletes its values on every card.
- **Numbers** are typed and shown in the reader's language, with or without thousand separators ("1.234,50" or "1,234.50").
- **Personal data:** a person field points to someone in the organization. When that person's account goes, the value empties; while it exists, the cards that name the person go into their data export.
- **What is shared:** the types, the abstract models, the forms, saving values and reading them from a file live in the core (`modulos/campos/`), so another module can have custom fields with its own tables and without this module, as the [contacts](#contacts) do.

## Recurring tasks

A task can repeat: every day, every week or two, every month, three or six months, or every year, optionally until a date. The `recorrencia` module comes with Cardume and can be left out (`MODULOS`).

- **The rule** (`Recorrencia`) sits on the task's open occurrence. It is set on its own page, reached from the "repeat" link on each open task, by whoever may manage tasks (`tarefas.gerenciar`), the task's assignee or its creator.
- **The series** counts from the due date of the task the rule was set on (or the day it was set, for a task without one), so a task due on the 31st every month falls on the last day of shorter months and comes back to the 31st.
- **On completion** the module listens to the core's `tarefa_concluida` signal and creates the next occurrence through `criar_tarefa`: same title, description, assignee, time of day, priority, tags, milestone mark, card, group and privacy, created in the name of the series' creator (so a private task stays visible to them), with the first due date of the series after the completed one's that has not passed yet. The rule moves to it and remembers the one it came from, which then shows "the next one is due on ...". Reopening a completed occurrence does not bring the rule back.
- **The series ends** after its last date, when the task's card is no longer active, or when someone stops it or deletes its open task; the occurrences already created stay. Changing a task's due date moves only that occurrence. An assignee who left the organization is not carried over.
- **Failures** are logged and never undo the completion.

## Description versions

Every change to a card's description is kept, so the team can see what changed, who changed it and when, and go back. The `versoes` module comes with Cardume and can be left out (`MODULOS`).

- **Keeping:** the module listens to the core's `card_editado` signal, which carries the fields that changed and their old values, and saves the new text (`Versao`). On a card's first change with the module on, it also keeps the text the card had before, marked as coming from before the history.
- **History:** a link on the card page, shown once there are versions, opens the history: newest first, each with its author and time and the words taken out (struck through) and put in (highlighted) since the one before.
- **Bringing back:** whoever may edit the card (`cards.editar`) makes an older text the description again; the module calls the core's `editar_card`, so the change reaches the timeline and becomes a new version.
- **Personal data:** the texts a person saved go into their data export, like their comments.

## Flow templates

A flow can start from a template instead of a blank set of columns. The `modelos` module comes with Cardume and can be left out (`MODULOS`).

- **Built in** (`modelos/embutidos.py`): sales, client projects, support, content, hiring, client onboarding and a simple team task board, each with its columns (types, WIP limits, expected hours), a description and, for most, custom fields, automations, color signal limits and a public form (a quote request for sales, a ticket form for support, an application for hiring) suited to that work. Their texts follow the language of whoever uses them, and the flow keeps them in that language.
- **The organization's own** (`Modelo`): whoever may configure a flow saves it as a template from the panel in its settings; the columns, the description and the modules' setup of the flow go (see *a flow's setup* under [Modules](#modules)), the cards and members do not. Saving and deleting templates goes to the audit log.
- **Using one:** the new flow page points to the templates page, open to whoever may create flows (`fluxos.criar`), where each template shows its columns and what it includes, and creates a flow, private or not, with the name given. The module calls the core's `criar_fluxo`, which takes columns described in full, and then `importar_fluxo`; the parts of modules that are off in the organization are left out, and the page says which.
- **Ready-made groups of tasks** (`GrupoPronto`, `modelos/grupos.py`): the tasks of a briefing or a delivery, each with a due date in days, the card's lead as assignee and the milestone mark, if any. Whoever may configure flows keeps them on their own page or from a card's group (private tasks stay out), whoever may manage tasks puts one on a card, and an automation can do it too. The core's `criar_grupo_com_tarefas` creates them with one line on the timeline. They follow the core's task groups feature.

## Use kits

A use kit sets an organization up for a kind of work in one step, so that being modular does not mean being hard to configure. Kits live in the `modelos` module (`modelos/kits.py`) and only admins apply them, since they turn modules on and off.

- **The kits:** communication agency (sales and production flows), customer support, sales, content team, hiring, and "just tasks". Each turns on the phase 3 modules that fit it (contacts, forms, the calendar, files: the agency all of them, hiring forms, the calendar and files, and so on), and "just tasks" which keeps only recurring tasks for teams that want nothing else in the way. Each one names the modules it turns on, its tags (with colors) and its flows, made from the built-in templates.
- **Applying one** turns on the kit's modules that the organization's plan includes (and the templates module itself), optionally turns off the others (and, for "just tasks", the core features it does without), optionally gives the organization the kit's words (tickets for support, deals and pipelines for sales, candidates for hiring, posts for content), creates the tags it lacks (an existing tag with the same name is reused) and creates the flows with their columns and modules' setup. Existing flows and cards do not change. Modules out of the plan are left out and the page says so. The audit log gets the modules changed, the flows created and the kit applied.
- **Where:** a panel in the settings' modules section, and, on the dashboard of an organization with no flows yet, a suggestion to its admins to start with a kit.

## Contacts

The organization's clients, suppliers and partners, kept by the `contatos` module, which comes with Cardume and can be left out (`MODULOS`).

- **A contact** (`Contato`) is a person or a company, with email, phone, website and notes; a person may belong to a company that is also a contact, with a job title. Contacts go in groups (`GrupoDeContatos`), such as clients or suppliers.
- **Fields of their own** (`contatos/campos.py`): whoever has `contatos.configurar` (admins) gives the contacts the fields the business needs, such as a tax number, the industry or the end of the contract, of the same types as the cards' [custom fields](#custom-fields). They are part of the contact's form and page, take part in the search and in the download of the contact's data, and the ones marked for it get a column in the list.
- **From a file** (`contatos/importacao.py`): with the [import](#import) module on, the list of contacts brings them from a spreadsheet or from what Google Contacts and Outlook export, for whoever may import and manage contacts. Companies that people's rows name are created or found by name, labels become groups, columns fill the contacts' own fields or make new ones, and what a field does not take goes to the notes. A contact is taken as already there when the email is the same, or the name and company are and one of the two has no email; it stays out unless the person says otherwise. A contact on a card, with an email or changed since is not undone. In a file of cards, a column such as "Client" links each card to its contacts, creating the missing ones.
- **On cards:** the card page lists the card's contacts; whoever may edit the card links an existing contact, chosen from a list or, with more than a hundred of them, looked up by name, email, phone or company, or creates one with a name and an email, and unlinks one. Each change writes "changed Contacts" in the card's timeline.
- **The contact's page** gathers the cards about the contact (for a company, also those about its people) that the reader may see, with their flows and columns, their emails and their latest timeline lines.
- **Emails from a card:** the card's Emails page holds its conversation with its contacts (`Mensagem`) and writes a new email to any of the card's contacts who have an email address, never to an address typed in, so the page cannot become a spam relay; an organization sends at most 60 an hour. The email goes from the installation's address (`DEFAULT_FROM_EMAIL`) under the sender's and the organization's names, replies go to the organization's service inbox when it has one working (the `contatos.sinais.endereco_de_resposta` signal) and to the sender otherwise, who gets a copy if they want, and each new email answers the previous one (`In-Reply-To`), so mail apps keep the conversation together. Sending writes a line in the card's timeline through `registrar_no_card`, the core's way for a module to write its own timeline lines. An email stays with the card, like a comment, when a contact is deleted.
- **Permissions:** `contatos.ver` to see contacts and a card's emails (members by default, not guests), `contatos.gerenciar` to create, change and delete them and their groups, and `contatos.enviar_email` to email a card's contacts.
- **Personal data:** a contact is personal data of someone outside the organization, which answers for it. The contact's page downloads everything kept about the contact as JSON, the emails with them included, and deletes the contact (its cards stay); both go to the audit log by the contact's number only, so the log keeps no copy of someone who asked to be forgotten.

## Service inbox

The `atendimento` module, built on contacts, gives each organization an email address whose emails become cards.

- **One mailbox for the installation:** whoever runs it sets up one mailbox that takes plus addressing (`CAIXA_ENDERECO`, as `atendimento@example.com`) and its IMAP access (`CAIXA_IMAP_*`). Each organization's address is that one with a random key after a "+" (`atendimento+3f9a1c2b7e@example.com`), so organizations need no setup of their own and a host serves them all with one mailbox. An organization may also have its own support address forward to it.
- **Reading:** the worker reads the mailbox's unread emails over IMAP with SSL every 2 minutes (`buscar_emails`), at most 50 a round, and marks each one read once taken in. The address it was sent to (`To`, `Cc` or the headers forwarding services fill) says whose it is.
- **What an email becomes:** a reply (its `In-Reply-To` or `References` name an email of one of the organization's cards) joins that card's conversation, wherever the card is, without the message it quotes. Any other email starts a new conversation: a card in the column the organization chose, with the email's subject as title and its text as description, led by whoever the organization chose, and the sender as a contact, found by their email or created. Either way the email shows on the card's Emails page, writes a line in its timeline and tells the card's people (the notifications module, when on). Answers written from the card come back to the inbox, so the whole conversation stays on the card.
- **What is left out:** automatic emails (`Auto-Submitted`, `Precedence: bulk`, mailing lists, bounces), so two robots cannot keep answering each other; an email already taken in (the same `Message-ID`); emails to a paused inbox or an organization with the module off. Emails that cannot be taken in yet stay unread for later: new conversations while no column is chosen, and anything past 200 an hour for one organization. An email that breaks while being read is logged and marked read, so it is not read again every round.
- **What it does not do:** it does not check who sent an email beyond what the mail server checks, so a forged sender could start a card under someone else's contact; it keeps the text, not attachments.
- **Permissions:** `atendimento.ver` to see the inbox page (members by default) and `atendimento.configurar` to choose the column, the lead and pause it (admins). Changes go to the audit log. A flow template keeps which of its columns received the inbox's emails, and the support kit turns the module on.

## WhatsApp

The `whatsapp` module, built on the service inbox (and so on contacts) and on files, brings the conversations of the organization's number on Meta's WhatsApp Business Platform (Cloud API) to the cards. It starts turned off. The setup guide is [WHATSAPP.md](WHATSAPP.md).

- **Straight to Meta:** each organization connects its own app at Meta, with no reseller in between and nothing for the installation to set up. The connection (`Conta`) is tried before it is saved: it reads the number, subscribes the app to the account and brings the templates. The access token and the app secret are kept as they are, because sending and checking need them; no page shows them back.
- **Every call out** goes to `WHATSAPP_API` (Meta's address, with the API's version), through `modulos/rede.py`: public addresses over HTTPS, no redirects. Each one carries the proof of the app secret, so a wrong secret shows up when connecting.
- **What Meta tells** arrives at `/whatsapp/<key>/`, a random address for each organization. It only counts with the right signature, an HMAC of the body with the app secret. Meta repeats itself and mixes the order, so a message is known by its id, and its status never goes back. Each thing in a notice is taken in on its own, one at a time per number, so two messages from someone new do not become two cards, and one that Cardume cannot read is logged, without its content, and does not hold the others. With the database out, Meta gets an error and tells again.
- **Which card:** the one of the message the person quotes; else the one where the conversation is happening (`Conversa.card`), while it is active or if the last message is less than a day old; else a new card, in the column the organization chose or in the service inbox's. Without a column, messages wait, and become cards when there is one. Writing from another card moves the conversation there.
- **Who it is:** WhatsApp gives an id of the person for that company, and the phone number except for whoever hides it behind a username. The conversation is found by either. A new one looks for the contact by phone, in any of the spellings WhatsApp has for Brazilian and Mexican mobiles, and creates it if needed. When someone changes numbers, the conversation and the contact follow.
- **Sending:** free text while the 24 hours of the person's last message last, and only approved templates after that, which is WhatsApp's rule. The message is saved before it goes, so news about it always finds it. If Meta refuses, it is erased and the page says why, keeping what was typed. If Meta does not answer, it stays, marked as one that may or may not have gone. At most 500 an hour for each organization.
- **Files:** a message brings only an id, and the worker fetches the file into the card's files, with new attempts for the seven days WhatsApp keeps it.
- **On the card:** the messages have their own page, which asks for news every 15 seconds; the card page shows the last one. The timeline gets one line an hour in each direction, and people are told once for each turn, not for each message.
- **Permissions:** `whatsapp.ver` to read and `whatsapp.enviar` to write (members by default), on the cards the person sees. Only admins connect the number. Connecting, changing and disconnecting go to the audit log.
- **Personal data:** the messages join the contact's export (`contatos.sinais.dados_do_contato`) and the member's own. Deleting the contact deletes the conversation, with the number; the messages stay on the card without a name.
- **What it does not do:** it does not send files, start a conversation without a template, or show what WhatsApp does not give to companies, such as calls and messages from groups.

## Client portal

The `portal` module, built on contacts and on files, gives an organization's contacts a place of their own, under its brand, to follow the work done for them. It starts turned off, because its sign-in page tells anyone that the organization uses this installation. It lives at `/portal/<organization>/`, and at `/portal/` on an organization's own domain.

- **Who comes in:** contacts to whom someone gave access, on the contact's page or on a card's portal page. They have no account and no password: they type their email and get a link that works once, for 30 minutes (7 days for the invitation). The link opens a page with a button, since mail filters open links to look at them. The sign-in page answers the same thing whether the address has access or not, and sends the email only after answering, so the time it takes tells nothing either.
- **Apart from members:** a contact's session (`portal/acesso.py`) is never a member's, nor the other way round. Every page checks the access again, so taking it away, changing the contact's email, deleting the contact or turning the module off closes the portal at once, wherever the person is signed in.
- **What they see:** the published cards linked to them or to their company, and nothing else. A card is published one by one (`Publicacao`), with a title and a text written for the client, and, if the team wants, the due date and the stage: the column the card is in on one of its flows. They also see its status in plain words (in progress, done, canceled) and its conversation. Its own title and description, the comments, tasks, people, fields, tags, other flows and other files never go there. `PublicacaoQuerySet.do_contato` is the only door, and `portal/novidades.py` decides what of a timeline is news to a client: the moves on the flow whose stage shows and the changes of status, since the card was published.
- **The conversation** (`Recado`) belongs to the card and is apart from its comments. The team writes from the card's portal page and picks which of the card's files go along; contacts answer with text and files, which join the card's files. Whoever wrote a message, or an admin, may delete it.
- **Requests:** if the organization chose a column for them, contacts make requests, which become cards there, already published to whoever asked, under the title they gave.
- **Telling people:** the card's people get a notice when a contact writes, and the lead of the requests when one arrives (the notifications module, when on). Contacts get an email about new messages and newly published cards, two minutes later, so that what happens together comes together; each email has a link that stops them. Changes of stage and status wait on the portal, without an email.
- **Limits:** 5 links and 30 messages an hour for each contact, 5 files a message, and the files count toward the organization's quota.
- **Permissions:** `portal.ver` to see what is on the portal and its conversations and `portal.publicar` to publish and write (members by default), on the cards the person sees; `portal.acessos` to give and take away access (admins). Settings and accesses go to the audit log, with contacts by number only. A flow template keeps which of its columns received the requests, and the agency and support kits turn the module on.
- **Personal data:** the access and the messages are in the download of the contact's data. Deleting the contact takes the access away and leaves the messages on the card without a name, like the emails.
- **What it does not do:** it has no approval buttons, one kind of request only, and no answers by email: the emails say so and point to the portal. It needs working email, since the link is the only way in.

## Installable app

The `aplicativo` module lets each member install the organization's Cardume on a phone or a computer, from the browser, with no app store: a progressive web app. It is the same site in a window of its own, with the organization's name, color and icon.

- **What makes it installable:** the `cabeca` panel puts in the members' pages a link to the web app manifest, the theme color and the iPhone's icon, and registers the service worker. The public pages of the organization (forms, client portal) leave it out. An "Install the app" page, in the account menu, explains how on each system and shows a button where the browser allows one.
- **Per organization:** the manifest has the organization's name, opens on its dashboard and covers the whole site, since signing in happens outside the organization's pages. Whoever is in two organizations reaches both from either app.
- **Open addresses, signed:** browsers fetch the manifest and the icons without cookies, so these addresses cannot ask who is there. They carry the organization's number signed (`servicos.chave`), and only its own pages give them; any other address answers 404, as everywhere else.
- **Icons** (`icones.py`, with Pillow): the square image an admin uploads in the module's settings, or the organization's logo when it is close to a square and not an SVG, or the initials of its name on its color. An uploaded image is decoded, resized and written again as a PNG; only PNG, JPEG and WebP are read, up to 4096 × 4096 pixels. Each icon's address changes with the name, the color, the logo and the icon, so browsers keep it for good.
- **Without a connection:** the service worker (`templates/aplicativo/trabalhador.js`) shows a page that says so and opens the wanted page again when the connection is back. It keeps nothing else: the organization's data does not stay on the device, and there is no working offline.
- **Needs HTTPS,** as browsers only install, and only run service workers on, secure addresses (`localhost` counts as one).

## Live updates

The `aovivo` module keeps an open board, list, Gantt view or card up to date with what other people change, within a few seconds.

- **What changed** (`mudancas.py`): one row per flow (`FluxoMudou`) and one per card (`CardMudou`) with the moment of the last change. It listens to the saving of cards, timeline lines, tasks, task groups, flow links, columns and flows rather than to the domain signals, because reordering a column, a private task or a column's new name fire none. What changes in one transaction is written once, after the commit; a failure there is logged and never reaches whoever made the change. `criar_cards_em_lote` writes without saving one by one, so it sends a signal of its own, `cards_em_lote`, meant only for the screen.
- **Asking** (`views.py`): while the page is visible, its script asks every `AOVIVO_SEGUNDOS` whether what it shows changed since the version it has. The answer takes five small queries, and is a 404 for whoever may not see the flow or the card. After ten minutes without a click or a key the page asks six times less often, and a hidden tab does not ask at all.
- **Updating** (`static/aovivo/aovivo.js`): when something changed, the script gets the same page again, as that person sees it, and changes only what is different inside the regions marked with `data-ao-vivo` and an `id`. A card that moved is the same element in another column. What is being typed, choices not saved yet, ticked boxes, open boxes, focus and scrolling stay. It waits while a card is being dragged and right after a click or a key. What changed is highlighted for a moment, and screen readers hear a short notice.
- **For other modules:** a change that writes a timeline line, as `registrar_no_card` does, already counts. One that shows on these pages without writing any calls `aovivo.mudancas.anotar(cards=..., fluxos=...)`, or waits for the next change. A page takes part with `data-ao-vivo="fluxo-<id>"` or `"card-<id>"` on a region with an `id`; elements that move or repeat need their own `id` too. After an update the document gets a `cardume:atualizado` event.
- **Why asking, and not a connection that stays open:** WebSockets or server-sent events would hold a connection for each open page, which the synchronous workers of a small installation cannot spare, and would need another kind of server and a message broker. The price is a few seconds of delay and a light request per open page.
- **What it does not do:** it does not show who else is on the page, and two people editing the same description at once still end with the last one saved ([description versions](#description-versions) keep both). The other pages (dashboard, tasks, calendar) do not update by themselves.

## Forms

Pages with questions whose answers become cards, kept by the `formularios` module, which comes with Cardume and can be left out (`MODULOS`).

- **A form** (`Formulario`) has a name, an opening text, its questions (`Pergunta`: short or long text, email, phone, number, date, one choice from a list, yes or no, files; required or not; one of them may name the card) and the column where its cards land. It is public (anyone with its link) or for the organization's members only, who sign in first; it can stop taking answers.
- **Its page** (`/o/<slug>/formularios/r/<key>/`) carries a random key, so it cannot be guessed, and shows the organization's name and color without its menu. It is not behind `com_organizacao`, since visitors are not members.
- **An answer** becomes a card through the core's `criar_card`, named by the title question (or by the form and the time), with the questions and answers in its description, and is kept (`Resposta`) with its card. A member's answer is in their name; a visitor's, in the system's.
- **Where else an answer goes** (`formularios/lugares.py`): each question may also send its answer to a place of another module, among those that are on in the column's flow. The forms module knows none of them by name (see *form answers* under [Modules](#modules)), so it works without any, and a place that is gone, or whose module is off, takes nothing.
  - *Contact:* the name, company, email, phone and the contacts' own fields make a contact linked to the card. Someone the organization already has, by email or, without one, by phone, is only linked: what a visitor writes never changes a contact. A company that does not exist is created; a visitor who says they are from one that does is not put in it, since its people see what the client portal publishes for it, and the contact's notes say so for the team to check. Choosing these places takes `contatos.gerenciar`.
  - *Custom fields* of the flow, by type; the editor refuses a list question with choices the field lacks. An answer that does not fit its field stays in the description only.
  - *Files:* a question of the type "files" (up to 5 at a time) puts them among the card's files. Without the files module it does not show. The size limit and the organization's quota hold, and visitors may send up to 200 MB an hour through a form.
  - Flow templates and use kits keep the places, custom fields by their name.
- **Against floods:** a field people do not see (robots fill it, and their answer is quietly dropped), a signed opening time (answers sent within 3 seconds, or a day later, are refused) and a limit of answers per minute per form. Nothing about the visitor (address, browser) is kept.
- **Managing** forms takes `formularios.gerenciar`; a form only points to columns of flows its editor sees. Creating, changing and deleting forms goes to the audit log. Whoever manages a form downloads all its answers as Excel or CSV, a column per question, which goes to the audit log; a card they do not see is left out of its row. A stored answer can be deleted when the person asks; the card stays and is handled like any other.

## Files

Files on cards and of the organization as a whole, kept by the `arquivos` module, which comes with Cardume and can be left out (`MODULOS`).

- **Where they live:** in the database. `Arquivo` holds the name, type, size, who uploaded it and when; its bytes are in `Conteudo`, one row per file, so listing files never loads them. The database copy keeps being the whole backup.
- **Limits:** each file is at most `ARQUIVOS_TAMANHO_MAXIMO_MB` (20 by default), and each organization stores at most its plan's `cota_de_arquivos_mb`, or the installation's `ARQUIVOS_COTA_MB` (1024 by default), counting its cards' files. The organization's files page shows how much is used.
- **Who sees them:** a card's files follow the card (whoever sees the card opens them; whoever may edit it uploads). The organization's own files need `arquivos.ver`; uploading needs `arquivos.enviar`, and people delete what they uploaded. `arquivos.gerenciar` deletes anyone's.
- **Downloads** always go out as attachments, with `nosniff` and a sandboxing content security policy: an HTML or SVG file opened in the browser could otherwise run scripts on Cardume's own address.
- **A picture on the card's face** (`Capa`): whoever may edit a card can put one of its pictures (PNG, JPEG or WebP) on its face on the board. Cardume keeps a small copy of it (`arquivos/imagens.py`: 560 by 280 pixels, in WebP), so a board never loads whole photos; the copy is always an image made by Cardume, which is why it can be shown in the page while the files themselves are only downloaded. It goes away with the file and does not count in the quota.
- **On the card's timeline,** uploading or deleting a file says the card's files changed. A person's data export lists the files they uploaded (names, sizes and dates, not their contents).

## Calendar

Events and due dates on a month calendar, kept by the `agenda` module, which comes with Cardume and can be left out (`MODULOS`).

- **An event** (`Compromisso`) has a title, a start and an end (`fim` is exclusive: an all-day event ends at the midnight after its last day), a place, a description, maybe a card and participants among the organization's people, and can be private. The form asks for it as people think of it: a day, a start and an end time (none means all day, no end means an hour), and a last day for what lasts longer.
- **Who sees it:** whoever created it or takes part always does. Everyone else sees the events that are not private and whose card, when there is one, they see. "organizacao.ver_tudo" sees everything, as with private tasks. Seeing the calendar takes `agenda.ver`; scheduling, `agenda.criar` (people change what they scheduled), and `agenda.gerenciar` changes anyone's.
- **The month page** shows, day by day, the events, the due dates of active cards and of open tasks the person sees, or only theirs; weeks start on the language's first day. On a phone it becomes a list of the days that have something.
- **Elsewhere:** the card page lists the card's events and schedules a new one on it, the dashboard shows the person's events for the next seven days, and the card's timeline says when its events change.
- **In other apps:** each member has a secret address (`Assinatura`) with their calendar in the iCalendar format: the events they see and the due dates of their open tasks, from two months back to a year ahead. Google Calendar, Outlook and phones subscribe to it; making a new address cancels the old one. The file is written by hand (`agenda/ics.py`), escaping and folding lines as RFC 5545 asks.
- A person's data export lists the events they created or take part in.

## Notifications

Notifications in the app and by email, from the `notificacoes` module, which comes with Cardume and can be left out (`MODULOS`) or turned off per organization.

- **What people hear about:** a task given to them, being made a card's lead or added to its team, being called with an @ in a comment, other comments on the cards they take part in (as lead, on the team or as creator), column and status changes on the cards they lead, and the modules' own notices, such as being added to an event. Nobody hears about what they did themselves; what an automation did says so.
- **How:** receivers of the domain signals (`tarefa_criada`, `tarefa_editada`, `card_editado`, `card_comentado`, `comentario_editado`, `card_entrou_na_coluna`, `status_alterado`) and of the modules' `aviso` signal create a `Notificacao` for each person who wants it, in the app (`no_app`), by email (`por_email`) or both. One that is for neither place is not created.
- **In the app:** the `topo` panel puts a bell with the number of unread ones beside the avatar. Its script asks for that number once a minute while the page is visible, and shows it on the installed app's icon. The bell opens the list, with the last 100 of the last 90 days; opening one marks it as read and leads to the card, the comment or the module's page. Those about something the person can no longer see are left out and stop counting.
- **By email:** the worker sends each person one email per organization once their oldest notification has waited two minutes, so a bulk action or a burst of comments makes one email. What the person has already read in the app, and tasks already done, stay out of it. One whose email keeps failing is given up after five tries.
- **The text is written when shown or sent:** in the person's language (`Usuario.idioma`, the language they last used the site in), with the organization's words for card and flow, its own domain in the links (`ENDERECO_DO_SITE` otherwise), and leaving out what the person can no longer see (a card made secret, a private task, an organization they left) or turned off in the meantime. A notification points to the card, task or comment instead of copying it.
- **Choices:** under Choose notifications, in the avatar menu, each member turns off what they do not want, per organization, by email (`Preferencia.desligados`) and in the app (`Preferencia.fora_do_app`); everything else comes.
- A person's data export lists what they turned off, how many notifications the app keeps for them and how many are waiting to go by email.

## Brand and white-label

- **Installation:** `MARCA_NOME` (the product's name, `Cardume` by default), `MARCA_COR` (the main color) and `MARCA_LOGO` (the address of a small logo, shown at the top of every page and as the tab icon). With these, a company can run Cardume under its own name.
- **Organization:** in the settings page, admins set the organization's name, main color and logo (PNG, JPEG, WebP or SVG, up to 256 KB, stored in the database). Inside the organization, its brand replaces the installation's.
- **Colors stay readable:** a main color is only accepted with enough contrast (WCAG AA, 4.5:1) for white text on buttons and for links on the page background; the lighter and darker shades are derived from it.
- **Source code link:** the AGPL requires offering the source code to everyone who uses a modified version over the network. The footer of every page links to `CODIGO_FONTE` (this repository by default); whoever changes the code points it to their own repository. Rebranding is allowed; the license notices and this link stay.
- **Own domain:** with `DOMINIOS_PROPRIOS=True`, an organization can also answer at its own address (`projetos.suaempresa.com.br`), set by whoever runs the installation in the admin. On that domain the organization's brand starts at the sign-in page, `/` leads to its dashboard and no other organization exists. Django then accepts any host, and `organizacoes/dominios.py` checks each request against the installation's hosts and the organizations' domains (unknown hosts get a 400). Caddy gets each domain's certificate on its first visit, after asking Cardume whether it knows the domain (`/dominios/permitido/`). Sessions are per domain, so people sign in again there.
- **Vocabulary:** an organization can swap the interface's words for "card" and "flow" (singular and plural, in each language) for the ones of its work: a support team speaks of tickets, a sales team of deals and pipelines (`Organizacao.vocabulario`, `organizacoes/vocabulario.py`). The words go into the interface's texts as they are translated, while the organization's pages are drawn (`com_organizacao` activates them), so every screen, message and module says them; placeholders such as `%(card)s`, longer words such as "Cardume" and the people's own content are never touched. The Portuguese sentences treat both words as masculine, so the settings ask for masculine words there. Changes go to the audit log.
- **In front of clients:** the [client portal](#client-portal) and the public forms wear the organization's brand, and answer at its own domain too. The [installable app](#installable-app) goes to the members' phones with the organization's name, color and icon.

## Organizations and access

- Shared database: every domain table has an `organizacao_id`, and URLs start with `/o/<slug>/`.
- A single place resolves access: the `com_organizacao` decorator looks up the organization by its slug, checks that the person is a member (otherwise it answers 404, so as not to reveal that the organization exists) and hands `organizacao` and `membro` to the view.
- Every query starts from objects already filtered by organization (`visiveis_para`), never from an `id` taken from the URL alone.
- Visibility:
  - **Private flow:** only admins, the flow's members and the people on its teams see it. **Guests** only see the flows they are members of, themselves or through a team, even public ones.
  - **Secret card:** only admins and the people taking part (lead, team, creator) see it.
  - **Private task:** only its creator, its assignee and whoever sees everything (`organizacao.ver_tudo`) see it, on the card page, on the board's task count and anywhere else; it leaves no trace in the card's timeline, which everyone who sees the card reads. A task without a card is only seen by its creator and its assignee.
  - A card that is only in flows the person cannot see is invisible to them, unless they take part in it.
- Teams (`Equipe`):
  - Admins put people together under a name on the People page; everyone in the organization sees who is on each team. A team says who, never what they may do: that is the profile's.
  - A flow opened to a team (`Fluxo.equipes`, in the flow's settings) follows it: whoever joins the team sees the flow from then on, and whoever leaves, or leaves the organization, no longer does. Deleting the team closes the flow to those who saw it only through the team.
  - A card takes people, not teams: adding a whole team to a card (on the card, in bulk from the list or by an automation) adds the people on it at that moment, and they stay whatever becomes of the team. In a comment, `@` and the team's name calls everyone on it, except those who cannot see the card, as with people. The filters find the cards led by someone on a team.
  - An organization that does not use teams turns them off among the core features; the flows already open to a team stay open to it, and still show it in their settings.
- Joining:
  - Admins add people on the People page by email. Whoever has an account with a confirmed email joins right away and gets an email saying so; anyone else gets an **invitation** (`Convite`) by email, valid for 14 days, with a link holding a random key.
  - The link's page asks the person to sign in, or sign up, with the invited email, and then to accept; another account sees that the invitation is not for it. Pending invitations also show on the person's home page, once their email is confirmed.
  - An installation can close its sign-up (`CADASTRO_ABERTO=False`): then only whoever comes from a pending invitation's link creates an account, and only with its email (`contas/adaptador.py`, `CadastroForm`). Company sign-in and the company's directory still create the accounts of the domains an organization proved to be its own.
  - Confirming the email is optional by default (`VERIFICACAO_DE_EMAIL`), so an unconfirmed account (`Usuario.email_confirmado`) may have been opened by someone else with that address. It is never added directly nor told about invitations: only the link sent to the address works. Accepting by the link does not confirm the email, because admins see the link too. Both accepting and confirming the account's email drop any other address left in the account before that, which could get a link to a new password.
  - The People page lists the pending ones with their link, to copy when the email did not go out, and lets admins send them again (another 14 days, same link) or cancel them. Sending, sending again and canceling go to the audit log; accepting is logged as adding the person, by whoever invited them.
  - The worker deletes expired invitations, and with them the email of someone who never joined.
- Access profiles:
  - Every action checks a **permission**, a code such as `cards.editar` (`organizacoes/permissoes.py` lists the core's; modules declare theirs in `Modulo.permissoes`, starting with the module's code). Views ask for one with `@com_organizacao(permissao="cards.editar")`, code with `membro.pode("cards.editar")` and templates with `{% if membro.permite.cards.editar %}`.
  - Built-in profiles: the **admin** can do everything; the **member** creates and edits flows, cards, tasks and tags and sees the public flows; the **guest** only sees the flows they were added to, comments and completes their own tasks.
  - **Custom profiles:** admins create them in the organization (Access profiles, from the People page) by ticking permissions, among them seeing every flow, card and task, private ones included. A profile in use cannot be deleted.
  - Administration (people, profiles, settings, plans and modules) is not a permission: only admins do it, so nobody can give themselves more than they have.
- Audit log:
  - The services write it (`organizacoes.auditoria.registrar`) when someone adds or removes a person, invites one or cancels an invitation, changes a person's profile, creates, changes or deletes a profile or a team (with a line for each person who joins or leaves it), changes the brand, turns modules on or off, creates or configures a flow, or deletes a tag. Each service takes the author as `por=`; without one the line says the system did it, as commands and, later, automations will.
  - It stores the action, its author, the person it was about and what changed (profile names, permission and module codes, old and new values), never a copy of anyone's name or email: people are references, so a deleted account leaves the log as "removed person". It stays as long as the organization.
  - Admins read it, filtered by action, under Settings → Audit log; the installation's operators, read-only, in the Django admin. Day-to-day work on cards stays in each card's timeline.

## Personal data

Cardume follows the LGPD and the GDPR for the people who use it. Each organization is responsible for the work it keeps in Cardume; the person is responsible for their own account.
- **Access and portability:** under My account (the avatar in the top bar), anyone downloads a JSON file with everything Cardume keeps about them: the account and its emails, the organizations they are in and the invitations waiting for them (when their email is confirmed), and in those organizations the cards they created, lead or are on the team of, their tasks and comments, the audit log lines they wrote or that are about them, and what the modules keep about them (such as the custom fields that name them). The content of organizations they left belongs to those organizations, whose admins answer for it.
- **Correction:** the same page changes the name; allauth's pages change the email and the password.
- **Erasure:** the same page deletes the account after the person types their email and password.
  - The organizations where the person was the only member go with it, and the page lists them first.
  - Invitations to the account's email go too.
  - In the others the person leaves; the audit log records it, and their cards, tasks and comments stay with the organization without their name (`SET_NULL` everywhere, no copied names).
  - The page refuses while the person is the only admin of an organization that still has other people: someone else must become admin first.
- Code: `contas/servicos.py` (`exportar_dados`, `apagar_conta`); new models that point to a person must say what happens to them when the account goes, and new personal data must show up in the export (a module's, through `Modulo.dados_pessoais`).

## Technical decisions

| Topic | Decision | Why |
|---|---|---|
| Language and framework | Python 3.15 in the Docker image (3.14 also works), Django 6.1 | Mature, with admin, ORM, migrations, forms and security built in. |
| Database | PostgreSQL | Transactions and row locks (card numbering, reordering), JSON for custom fields, search. |
| Interface | Django templates + HTMX + hand-written JavaScript | A single application to install, fast pages, no front-end build step. |
| Sign-in | django-allauth (email and password) | Sign-up, password reset and email verification out of the box; company accounts come from a module of ours, `sso`, because each organization brings its own provider and the rules for whose account it may open are the hard part. |
| Configuration | Environment variables (`python-decouple`, `DATABASE_URL`) | The twelve-factor pattern, easy on any host. |
| Static files | whitenoise | No separate web server needed to get started. |
| Translations | Django's i18n: `{% translate %}` and `gettext` in the code, catalogs in `locale/`, date formats in `config/formatos/` | The language comes from the switch in the account menu, or at the top of the pages for whoever is not signed in (a cookie) or from the browser. Stored data is never translated: events keep field names and statuses as codes, and the screen shows them in the reader's language. |
| Deployment | `Dockerfile` and `compose.yaml` (PostgreSQL, the app, and Caddy for HTTPS) | Self-hosting in a few commands, and CI boots the same setup a server would. |
| Queue and scheduling | Each module keeps its scheduled work in its own table (automations: `Execucao`, with the time to run it), and one worker process (`manage.py trabalhador`) picks it up every 30 seconds with `SELECT ... FOR UPDATE SKIP LOCKED` | No Redis and no extra dependency: PostgreSQL already does it, and several workers can run side by side. Django 6.1's tasks API ships no database backend yet; moving to it later only changes how the work is queued. |
| Real time *(phase 6)* | First, periodic refresh through HTMX; later, Server-Sent Events | Starts simple and needs no extra infrastructure. |
| Files | In PostgreSQL, a table of their own (`Conteudo`) apart from their descriptions, with a size limit per file and a storage quota per organization (its plan's, or the installation's) | A copy of the database stays a copy of Cardume, with no disk or bucket to back up apart and nothing more to run. It suits files of a team's daily work, up to tens of megabytes each; object storage (S3 or compatible, through `django-storages`) can come later, behind the same services, for installations that need much more. |
| Spreadsheets | Excel workbooks written by hand (`trabalho/planilhas.py`), next to CSV; read with `openpyxl`, only when importing | Writing takes a few XML files we choose; reading must take whatever other programs write. The CSV stays for any other spreadsheet. |
| API | REST over JSON with plain Django views, versioned under `/o/<slug>/api/v1/`, and keys per person and organization of which only a hash is stored; outgoing webhooks signed with HMAC-SHA256, sent and tried again by the worker | For the mobile app, integrations and BI tools. A dozen addresses need no framework, and the views reuse the pages' forms and services, so the API checks and does exactly what the pages do. |

## Reports

The `relatorios` module rebuilds a flow's numbers from the move `Eventos` (link, move, unlink), which store the flow, the source column, the target column and the moment. Nothing is stored for the reports: they are computed when someone opens them, over the cards that person may see, so a secret card never shows up in someone else's numbers.

`relatorios/metricas.py` reads the timeline as **stays**: a card's time in the flow, from being linked to being unlinked, split into its time in each column. A card unlinked and linked again has two stays. On top of them:

- **Lead time:** from entering the flow until the first time the card reaches a column of the done type. The report shows the median and the 85th percentile (85% of the cards finished within it). A card that entered straight into a done column (recorded already finished) counts as finished, without a lead time; one that an import brought in that way does not count, since it was finished somewhere else, on a day the timeline does not know.
- **Time in each column:** the median time of the stays in each column that ended in the period, next to the column's expected time; done columns are left out.
- **Throughput:** cards that reached a done column in the period, per week up to about three months and per month beyond.
- **WIP:** the cards in each column now, next to its limit.
- **Comparisons:** the cards finished (with their median lead time) and the ones still open, by lead, team member and tag. They use the lead, team and tags each card has today: the timeline does not keep who led a card at each moment.

The period is the last 30, 90 or 365 days or two dates of up to three years. The download has one line per stay in the period, with the card's dates, its lead time and its days in each column, as an Excel workbook or as CSV (see [Spreadsheets](#spreadsheets)).

The reports module can be turned off in a single flow. Custom dashboards build on the same metrics (see [Metrics dashboards](#metrics-dashboards)).

## Flows with many cards

Delivered cards stay in their flow, so a team that finishes 20 a week has a thousand in a year. A page never draws them all:

- **Two steps** (`trabalho/consultas.py`): a page first reads only the ids of the links the person sees, with the filters, which is quick for thousands of them. It counts them, chooses the ones it shows and loads just those, with what a card face needs (`carregar`).
- **The board** shows 50 cards per column: the first ones or, in a done column, the ones that got there last, wherever they sit in it. The link at the column's foot brings 100 more, in the address (`ate-<column>=150`), so a reload, a shared link and a live update keep them. The count and the WIP limit are always about every card. A card dropped or created at the end of a column that has more goes right after the ones on the screen, where the person left it.
- **The list** comes in pages of 100, and the spreadsheets have every card. **My tasks** also comes in pages of 100, in the order of its groups, with the finished ones on the first page. **The Gantt view** leaves out old finished work.
- **Moving a card** does not renumber the column. Positions leave gaps (`ESPACO`), the card takes one in the middle, and only when there is none do the cards after it step forward, in one query. Moves in the same flow happen one at a time.
- **PostgreSQL's JIT** is off for Cardume's connections (`trabalho/apps.py`): it took over 100 ms to compile a query that runs in a few.

## Gantt view

The `cronograma` module shows a flow as a Gantt chart, a tab beside Board and List (the `visoes` panel). Each card the person sees, with the board's filters, is a bar from its start to its due date, grouped by the column it is in, with today marked; the bar takes the card's color signal, and a finished card's is grey.

- **The due date** is the core's (`Card.prazo`). A card without one is listed under the chart until it gets one.
- **The start** is the module's (`Inicio`, one per card). Without one, the bar starts on the day the card entered the flow (`Vinculo.entrou_no_fluxo_em`) and has a faded end, so a planned start and a guessed one look different. A start after the due date shows the due date alone.
- **The window** is whole weeks from a Monday: 5 weeks with a mark per day, 3 months (the default, from the week before this one) or 6 months with a mark per week, with arrows to move it. Bars that go past it are cut flat at the edge; cards wholly outside it say when they ended or start. Finished cards (closed, or in a done column) that ended before the window or have no due date are only counted under the chart; going back in time brings the former into view.
- **Changing dates:** whoever may edit cards (`cards.editar`) sets a card's start and due date in the chart. The due date goes through the core's `editar_card`, the start writes "changed planned start" in the card's timeline (`registrar_edicao`), and a start after the due date is refused.
- The module can be turned off in a single flow; the agency and content kits list it.

## Metrics dashboards

The `indicadores` module lets a team build its own dashboards (`Painel`), each a set of metrics (`Indicador`) side by side on a six-column grid, a third, half or the whole row each. It builds on the reports (`requer`): turning it on turns them on.

- **Types:** a number of cards; cards grouped by column (with the WIP limit), lead, tag, status or flow, as bars, the rest joining in "Others" past eight; cards finished per week, the reports' column chart; the lead time (median and 85th percentile); and a list of cards by due date, eight at most.
- **Filters:** a flow or every flow, the status, a tag, the lead (any, none, or "led by whoever is looking", so one shared dashboard shows each person their own cards) and the due date (late, due in the next 7 days, without one). Throughput and lead time count what finished in the last weeks (2 to 26) of one flow, from its timeline (`relatorios.metricas.passagens`), so cards that have since left it still count, and the status and due date filters do not apply to them. The form shows only the fields of the chosen type (CSS `:has`), and its validation empties the others.
- **Computed when opened:** nothing is stored but the settings (`calculo.py`). Each person sees the numbers of the cards they may see, as in the reports, and a metric about a flow they do not see says so instead.
- **Shared or personal:** a dashboard is either shown to the organization (`dono` empty) or kept to whoever built it (`dono`, gone with their account). Members see the shared ones and build their own; changing or deleting shared ones, and sharing, takes `indicadores.gerenciar`, and goes to the audit log; personal ones stay out of it.
- **A quick start:** a new dashboard can start from the metrics most teams follow in a flow (open and late cards, lead time, cards by column and by lead, finished per week, due in the next 7 days), all of which can be changed.
- **What goes away:** a deleted tag or flow leaves its name in the metric (`tag_nome`, `fluxo_nome`), which then asks for another one instead of silently counting everything.
- Every kit with reports lists it, and the demo has a shared dashboard with one metric of each type and a personal one.

## Spreadsheets

Every table people download (a flow's list, a report's cards, the team's hours) is built once as a `Planilha` in `trabalho/planilhas.py`, with its header and rows of typed values (text, numbers, decimals, dates, moments), and goes out as either format:

- **Excel (.xlsx):** written by hand, a handful of XML files in a zip, so Cardume needs no library for it. Numbers and dates go in as such, so they sum and sort; the header is bold, stays in place and has a filter on each column; dates use the spreadsheet's own short formats, which it shows in its user's language. Text is always text, never a formula.
- **CSV:** for any spreadsheet. It uses a semicolon and a decimal comma in Portuguese and starts with a byte order mark, so spreadsheets open it as UTF-8 with the columns in place. A text starting with `=`, `+`, `-` or `@` gets a leading apostrophe, so a spreadsheet does not run it as a formula.

The list's download takes the board's filters and the list's order. A module's card face lines become columns; a module gives a `Detalhe` a `planilha` value when the spreadsheet should get something other than the text (the custom fields give numbers, dates and the whole of a long text).

## Time tracking

The `horas` module records the time each person worked on each card. It comes with Cardume but starts turned off in each organization, because not every team counts hours and it adds a panel to every card; the agency and customer support kits turn it on. It can be turned off in a single flow: a card then takes no hours while none of its flows has the module on.

- **An entry** (`Registro`) is a card, a person, a day and a number of minutes, with an optional line on what was done. One entry goes up to 24 hours; longer work is one entry per day. Times are typed as people say them: `1h30`, `1:30`, `45min`, `1,5` or `1.5`.
- **The timer** (`Cronometro`) is one per member. Starting it on another card stops the one running and records its time first. Stopping it records an entry on the day it started, capped at 24 hours; under a minute records nothing. It can also be discarded.
- **Expected hours** (`Previsao`) are a card's estimate, set by whoever may edit the card. The card panel shows the hours so far against them and says when they went over.
- **Who does what:** members see the hours on the cards (`horas.ver`) and record and correct their own (`horas.registrar`); admins, or a profile with `horas.gerenciar`, see each person's timesheet and the team's hours and correct anyone's entries, which then show who corrected them. Guests get none of these unless a profile gives them.
- **The timesheet** is a person's week: one line per card, one column per day, and the totals. **The team's hours** cover a period (this week, this month, last month or two dates up to about three years), by card, with each card's total against its expected hours, and by person, and download as Excel or CSV. The flow filter takes the cards that were ever in the flow, from the timeline's link events, so the hours of a card that left it still count.
- **Cards the viewer does not see** still count in the totals, so they match whoever looks, but come together in one line with no title.
- An entry keeps its person with `SET_NULL`: when an account goes, its hours stay with the organization without a name. The entries and the timer show up in the person's data export.

## REST API

The `api` module (reference: [API.md](API.md)) lets other systems read and change an organization's work. It comes with Cardume but starts turned off, because an integration is a deliberate choice.

- **Keys** (`ChaveDeApi`): each person creates theirs, for one organization, read-only or not, for 30 days, 90 days, a year or until revoked. A key acts with its person's access (`Membro`), so it sees and changes only what they could on the pages, and stops working when the person leaves (their keys there are deleted, so coming back does not revive them), loses `api.usar` or is deactivated. Only a SHA-256 hash (`resumo`) and the first characters (`prefixo`) are stored; the key itself, `cdm_` and 40 random characters, is shown once. Admins see and revoke everyone's keys; creating and revoking go to the audit log, and the person's keys to their data export.
- **Checking a request** (`api/acesso.py`, `com_chave`): only the `Authorization: Bearer` header counts, never the session, so the views need no CSRF protection and a page on another site cannot borrow someone's sign-in. Then the organization in the address must be the key's (and the domain's, on an organization's own domain), the module on and the person allowed. 120 requests a minute per key, counted in the cache like the public forms. The time of last use is written at most once a minute.
- **The views** (`api/v1.py`) call the core's services and validate with the pages' own forms (`CardForm`, `TarefaDoCardForm`), so a rule changes in one place. Visibility comes from the same queries (`visiveis_para`): a secret card answers 404, and a card's private flows the person does not see stay out of it. A turned off core feature (secret cards, child cards, private tasks, task groups) answers `recurso_desligado` instead of being ignored.
- **The answers** (`api/dados.py`) use the models' field names, pages with links to the next one, and errors with a stable code and a translated message.
- **Versions:** the addresses start with `v1/`; a change that would break programs gets a `v2/` beside it.

## Webhooks

The `webhooks` module (reference: [API.md](API.md#webhooks)) tells other systems when something changes. It builds on the API (`requer=("api",)`), because a webhook's body uses the API's representation of cards, tasks and comments (`api/dados.py`), and it starts turned off.

- **What is sent:** `webhooks/eventos.py` listens to the domain signals (card created, edited, moved, out of a flow, status, comment, deleted; task created, edited, completed, deleted), which fire after the commit, and queues one `Entrega` per interested webhook, with the body built once. Secret cards and private tasks are skipped. A receiver that fails is logged and never breaks the change that fired it.
- **Sending** (`webhooks/entrega.py`): the platform's worker picks the due deliveries (`SELECT ... FOR UPDATE SKIP LOCKED`, reserved for two minutes), signs them (`X-Cardume-Assinatura: t=<time>,v1=<HMAC-SHA256 of "t.body">`, with the webhook's own secret) and POSTs them with a 10-second limit, without following redirects. A failure is tried again after 1 minute, 5 and 30 minutes, 2, 6, 12 and 24 hours; after 5 deliveries in a row fail to the end, the webhook turns itself off (`motivo="falhas"`), with a line in the audit log. Deliveries older than 30 days are deleted.
- **Where a webhook may point** (`webhooks/destino.py`, on top of `modulos/rede.py`): only HTTPS addresses whose every resolved address is public (`ipaddress.is_global`), checked when the webhook is saved and again when each delivery connects. The connection goes to the address that was checked (`Saida.conectar`, plugged into `http.client`), while TLS still checks the certificate against the name, so a name that changes its answer between the check and the connection (DNS rebinding) cannot lead inside; proxies from the environment are ignored for the same reason. `WEBHOOKS_REDE_INTERNA` lifts this for installations that integrate with their own network.
- **The pages** (`webhooks/views.py`): the list, a webhook with its secret, a test delivery sent at once and tried only once, and its last 30 deliveries with their bodies, each failed one sent again on request. Managing them takes the `webhooks.gerenciar` permission, which members do not have by default.
- **A flow that is deleted** keeps its name in the webhook (`fluxo_nome`), which then sends nothing until another flow, or all, is chosen, instead of starting to send every flow's events.
- **Personal data:** a delivery's body carries the names of the people in it (the author, the card's lead and team) as they were when it was sent; deliveries are deleted after 30 days, so an erased person's name leaves them by then, and they are not part of a person's data export.

## Company sign-in

The `sso` module lets an organization's people come in with their company's account, through OpenID Connect or SAML 2.0 (setup guide: [SSO.md](SSO.md)). Each organization has at most one provider (`ContaDaEmpresa`). It starts turned off.

- **The threat:** any organization's admin can point Cardume to a provider they control, and that provider can claim any email. So an organization's provider only speaks for the email domains the organization proved to own with a DNS record (`Dominio`, `sso/dominios.py`), and a domain has one owner at a time. Staff accounts never come in through a provider.
- **The way there and back** (`sso/pedidos.py`): each sign-in under way is kept in the browser's session under a one-time name (`state`, SAML's `RelayState`), good for one return within 10 minutes, so nobody can finish in one browser what started in another.
- **OpenID Connect** (`sso/oidc.py`): the authorization code flow with PKCE and `nonce`. The ID token is checked with PyJWT against the provider's published keys: signature (asymmetric algorithms only), issuer, audience, expiry and nonce. For Google, the `hd` claim must be a confirmed domain too. The provider's addresses are called through `modulos/rede.py`, like the webhooks (`sso/provedor.py`); `SSO_REDE_INTERNA` allows internal ones.
- **SAML** (`sso/saml.py`): python3-saml checks the response's signature against the certificates in the provider's metadata, its issuer, audience, address and dates. Two things it lets through when missing are required here: an audience, and an assertion that names our request, because the outside of the message may not be signed. The response comes in a POST from another site, to which browsers do not attach the session's cookie, so a small page of ours posts it again. A response without a request (the provider's panel) starts a sign-in instead of being trusted. A signature that does not check makes the metadata be read again, at most once a minute, in case the certificate changed.
- **Whose account it is** (`servicos.receber`): the one linked to the provider's identifier (`Vinculo`), else the one with the email, else a new one without a password. An email already linked to another identifier is refused, because addresses get reused. When the account never confirmed its email, its password and its other emails are dropped, since someone else may have opened it in advance, and the `conta_retomada` signal (`contas/sinais.py`) has the API and the calendar drop its keys and secret addresses. Then the person needs a membership, an invitation or the organization's `entrada_automatica`, which never makes an admin.
- **Requiring it** (`servicos.precisa_entrar`): the session keeps, by organization, when the person last came in. Pages ask for it again after 12 hours, and what an open page sends (forms, HTMX) after 24, so nobody loses what they were typing. Admins are left out, against lockouts, and so are people whose email is not in a confirmed domain, and API keys.
- **Setting it up:** the sign-in only turns on with a confirmed domain and after a test that worked. Changing the provider (its issuer or entity ID) or the client turns it off and drops the links, whose identifiers belonged to the other one. The client secret is stored as it is, because it goes to the provider, and is never shown back.
- **What visitors see** when something fails is a sentence of ours; the provider's own message goes to the log and to the admin's test.
- **Leaving the organization** drops the link, and the links are part of a person's data export.
- **For other modules:** before someone joins without an invitation, the `entrada_sem_convite` signal (`sso/sinais.py`) lets a module that knows better refuse them.

## Company directory

The `diretorio` module lets the company's directory (Microsoft Entra ID, Okta and others) bring people into an organization, keep their name and email up to date, give them an access profile through its groups and take them out, through SCIM 2.0 (setup guide: [SCIM.md](SCIM.md)). It needs `sso`, for the domains, and starts turned off.

- **The threat** is the same as in company sign-in: any organization's admin can write to this service with a key of their own. So the directory only speaks for people whose email is in a domain the organization confirmed (`Dominio.confirmados`), and does not even see the other members (`servicos.usuarios`): asking for one answers 404. An account whose email was never confirmed goes through `sso.servicos.confirmar_dono` before it is let in, and the installation's staff accounts are never changed.
- **The key** (`Diretorio`): one per organization, shown once and stored as a hash, like the API's. It starts with `cdmdir_`. Making another one stops the old one at once. Only the `Authorization: Bearer` header counts, never the session (`scim.do_diretorio`).
- **The language** (`protocolo.py`): it reads what a directory sends into plain data, and keeps only what Cardume uses: user name, external id, name, emails, whether the person is active, and a group's name and members. Everything else is accepted and dropped, the password first. Filters take `eq` and `and`, which is all that directories use. Two habits of Entra ID are allowed for: `"False"` as text, and members removed by a list in the value. `esquemas.py` describes exactly this to whoever asks.
- **What maps to what** (`servicos.py`): a SCIM user's `id` is the account's number, and `active` is being a member of the organization. Deactivating removes the membership and keeps the record (`Pessoa`), since directories go on asking about people they turned off; DELETE drops the record too. The account itself is never deleted, because it may be in other organizations. A member the directory did not know yet is adopted, with the profile they have.
- **The account's email and name** follow the directory while the email is in a confirmed domain. The old address leaves the account, since the company may give it to someone else; a name the person chose stays.
- **Profiles:** who comes in gets the directory's default one, or a pending invitation's. A group can have a profile (`Grupo`); with several, the one that allows the most counts. `acesso_pelo_grupo` tells a profile that came from a group, which goes back to the default when the person leaves it, from one an admin chose, which stays. Admins are neither made nor changed by a directory, and the last one cannot be taken out.
- **Coming back:** someone the directory has a record of and who is not in the organization does not join through company sign-in without an invitation (`barrar_quem_saiu`).
- **At the same time:** directories send several requests at once, so what changes an organization's people or groups holds a lock on its `Diretorio` row. The limit is 1,500 requests a minute.

## Import

The `importacao` module brings cards from a spreadsheet (Excel or CSV, whatever tool it came out of) or a Trello board (the JSON Trello exports) into a new flow or one that exists. It takes the `importacao.importar` permission, which admins have and an access profile can give. Other modules bring their own things the same way, with an importer (`Modulo.importador`): the contacts are the first.

- **Reading** (`importacao/leitura.py`): every file becomes a `Tabela`: a header, rows of typed values and, for Trello, what a cell cannot hold (checklists, comments, whether the card was archived). A CSV's encoding and separator are found out, not asked. Files go up to 20 MB, 5,000 rows and 100 columns; a workbook, which is a zip, is refused before opening when what is inside is too big. Workbooks are read with `openpyxl`.
- **The plan** (`importacao/plano.py`): where each column goes is guessed from its name, in Portuguese and English, and the person changes what they want. The same function, `planejar`, feeds the check page and the import, so what is shown is what is done. A "Status" column whose values are stages becomes the flow's column; dates such as 03/04 follow the file's own unambiguous dates, or the language; people are matched by email or full name. A value its place does not take (a person who is not in the organization, a date nobody understands) goes into the card's description under the column's name, and the page says so.
- **The flow:** a new one gets the board's lists, or the file's stages, as columns, with the ones that sound finished ("Done", "Entregue") as done columns. In an existing one, a stage with no column of the same name goes where the person says, and cards whose title the flow already has are left out, unless they say otherwise.
- **Creating** (`trabalho.servicos.criar_cards_em_lote`): all the cards or none, in a fixed number of queries. It writes the timeline (who imported the card, from which file) but fires no domain signals other than `cards_em_lote`, which only refreshes open pages: bringing in work that already existed must not send hundreds of emails, webhooks or automations. It checks the same rules as the other services: only members take part in cards, only the organization's own flows and tags.
- **Who may what:** the import never does more than the person could by hand: creating a flow takes `fluxos.criar`, new tags take `tags.gerenciar`, a new custom field takes `fluxos.configurar`, and only flows the person sees can be chosen.
- **Undoing** deletes the import's cards that nobody has used since, and says which ones stay. `trabalho.servicos.cards_sem_uso` tells them apart: no newer line in the timeline or task, and no row about the card in any table that had none right after the import, the modules' tables included, so a module needs to do nothing for its data to be respected. The flow, tags, fields and contacts created with the import stay.
- **Something else than cards** (`importacao/outros.py`): the same upload, draft, check page and undoing, at `importacao/de/<module>/`, for what a module's importer brings. The importer matches the columns, plans (`planejar` returns a `Previa`: a sample, what else comes along, what stays out and why), creates and tells which ones nobody has used since; the import keeps their ids (`Importacao.criados`). Only spreadsheets: a Trello board has cards.
- **Drafts:** between the upload and the import, the file's table is kept in the database, seen only by who sent it, for two days, at most five per person. Once imported, only the file's name and which cards came from it are kept.

## Roadmap

From phase 2 on, each item is a [module](#modules), unless it changes the core. Hosting, onboarding, support and contracts are services offered by whoever runs Cardume, not features of the software; the software helps with data import, flow templates and the documents companies ask for when they assess a supplier.

1. **Core (done):** organizations and members; flows with columns (type, WIP limit, expected time); cards with number, description, lead, team, tags, due date, status, parent card and privacy; one card in several flows; kanban board with drag and drop and filters; tasks; timeline with comments; personal dashboard; card search; the interface in Portuguese and English.
   - **Platform (done):** modules (registry, installation, plans set by the installation, per-organization switches, routes, menu, panels, periodic work run by the worker, audit log actions), brand (installation and organization) and each organization's own domain with automatic HTTPS are done; billing for plans stays out of the core, at most as a module. The CI runs the tests with the built-in modules and with the core alone.
   - **Access and audit (done, before phase 2):** access profiles with fine-grained permissions, which modules also declare; private tasks; the organization's audit log; data subject requests (LGPD, GDPR: exporting, correcting and erasing a person's data); a security policy (`SECURITY.md`) and a backup guide (`docs/BACKUP.md`) checked by the CI. They come before the automations because every automation and module will check permissions and must leave a trail.
2. **Automations (done):** per-column rules (trigger, delay, conditions, and actions such as linking to another flow, changing the status, adding tags and tasks, setting the lead, creating a child card) and the platform's worker are done, in the `automacoes` module, and so are the color signals (due date, time in the column, time without activity), in `sinalizacao`, the custom fields, in `campos`, and the recurring tasks, in `recorrencia`. Task groups are in the core, description versions in `versoes`, the list view with bulk actions in the core, and the flow templates in `modelos`.
3. **Relationships (done):** contacts and contact groups are done, in the `contatos` module, forms that create cards, in `formularios`, organization and card files with a storage quota, in `arquivos`, and the calendar with events that can be private, in `agenda`. Email invitations to organizations are done too, in the core, and email notifications, in `notificacoes`. Emails to a card's contacts are done too, in `contatos`, and the service inbox by email, in `atendimento`. Phase 3 is done; WhatsApp joined the inbox in phase 5, and other channels (chat) may come later.
4. **Reports and time** (done): the flow report with the metrics above is done, in `relatorios`, and so is time tracking on cards, with a timer, timesheets and the team's hours, in `horas`; the list, the reports and the hours download as Excel or CSV, the Gantt view is in `cronograma` and custom dashboards are in `indicadores`.
5. **Integrations (done):** the REST API with access keys is done, in `api`, so are signed webhooks, in `webhooks`, sign-in with the company's account through OpenID Connect (Google Workspace, Microsoft Entra ID and others) or SAML, in `sso`, data import from spreadsheets and Trello, in `importacao`, and people coming and going with the company's directory (SCIM), in `diretorio`; and WhatsApp through Meta's official platform, in `whatsapp`.
6. **Portal and mobile (done):** the client portal, with its feed and the organization's brand, is done, in `portal`, and so are the installable app (PWA), in `aplicativo`, and pages that update by themselves, in `aovivo`; native apps are left for later.

Done in parallel with phase 1: the Docker image and `docker compose` for self-hosting.
