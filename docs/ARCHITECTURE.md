# Cardume's architecture

Cardume is an open-source (AGPL-3.0) platform for managing a team's work in **flows**. The unit of work is the **card**, which can be in **several flows at once**: the same project can move through the sales, production and billing flows, each in its own column, with no copies.

This document describes the concepts, the architecture decisions and the roadmap. The features and the color palette (blue, green, yellow and red over neutral grays) are inspired by what already exists in the workflow management market; the code, the texts, the names, the logo and the screen design are the project's own.

## Principles

- **Self-hostable:** runs on Python and PostgreSQL, with no paid service required. Optional features (email, file storage, social login) use open standards (SMTP, S3, OIDC).
- **A modular monolith:** a single Django project, with one app per area of the domain. Simpler to install, test and maintain than several services.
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
| `painel`, `busca` | dashboard, search | views |
| `entrada`, `andamento`, `finalizado` | intake, in progress, done (column types) | `Coluna.Tipo` |
| `criar`, `mover`, `vincular`, `concluir`, `comentar` | create, move, link, complete, comment | service function names |

## Concepts

| Concept | What it is |
|---|---|
| Organization | The workspace of a company or team. All data belongs to an organization. |
| Member | A person in an organization, with a role: admin, member or guest. |
| Flow | A board of columns (kanban). It can be public within the organization or private (only the flow's members see it). |
| Column | A stage of the flow. It has a type (intake, in progress or done), a WIP limit and an expected time for a card to stay. |
| Card | The work item: a project, client, ticket, request. It has a sequential number within the organization, description, lead, team, tags, due date, status (active, done, canceled), privacy (secret) and can have a parent card. |
| Flow link | A card's presence in a flow: which column it is in, at what position and since when. A card has at most one link per flow, and as many links as it likes in different flows. |
| Task | Something to do, with an assignee, due date and priority, attached to a card or not. |
| Tag | A colored label of the organization, used on cards for filtering and, later, as a condition for automations. |
| Event | One line in the card's timeline: creation, comment, move, link, status change, completed task, edit. It is also the basis for the reports. |
| Contact *(phase 3)* | A client, supplier or partner, linked to cards; gathers the history of all their cards. |
| Automation *(phase 2)* | A rule attached to a column: when a card enters it (or another trigger fires), after a delay, if the conditions hold, it runs actions. |
| Form *(phase 3)* | A public or internal page whose answers become cards in a flow. |
| Portal *(phase 6)* | An area where contacts (clients) follow the cards published to them and make requests. |

## Layers

```
browser (HTML + HTMX)          mobile app / integrations (phase 5)
        │                                   │
   HTML views (Django)               REST API (phase 5)
        └───────────────┬───────────────────┘
                 services (rules)
                        │  write an Evento and fire domain signals (after commit)
        ┌───────────────┼───────────────┬──────────────┐
   automations      webhooks       notifications     reports
   (phase 2)        (phase 5)      (phase 3)         (read the Eventos)
                        │
                 models (PostgreSQL)
```

- **Models** (`models.py`): data and reusable queries, such as `Fluxo.objects.visiveis_para(membro)` and `Card.objects.visiveis_para(membro)`.
- **Services** (`servicos.py`): the only functions that change the state of the work (`criar_card`, `mover_card`, `vincular_card`, `comentar`...). Each one runs in a transaction, writes an `Evento` and, after the commit, fires a signal from `sinais.py` (`card_entrou_na_coluna`, `tarefa_concluida`...). That way the automations and webhooks of the next phases only need to listen to the signals, without touching the pages.
- **Views:** take the request, resolve the organization and the role (`organizacoes/acesso.py`), call services and return HTML. The dynamic parts use HTMX (adding a card without reloading, completing a task) and a small hand-written JavaScript file for drag and drop on the board.

## Organizations and access

- Shared database: every domain table has an `organizacao_id`, and URLs start with `/o/<slug>/`.
- A single place resolves access: the `com_organizacao` decorator looks up the organization by its slug, checks that the person is a member (otherwise it answers 404, so as not to reveal that the organization exists) and hands `organizacao` and `membro` to the view.
- Every query starts from objects already filtered by organization (`visiveis_para`), never from an `id` taken from the URL alone.
- Visibility:
  - **Private flow:** only admins and the flow's members see it. **Guests** only see the flows they are members of, even public ones.
  - **Secret card:** only admins and the people taking part (lead, team, creator) see it.
  - A card that is only in flows the person cannot see is invisible to them, unless they take part in it.
- Roles: the **admin** manages members, flows and everything else; the **member** creates and edits flows, cards and tasks; the **guest** sees and comments, without editing. Fine-grained access profiles come in phase 5.

## Technical decisions

| Topic | Decision | Why |
|---|---|---|
| Language and framework | Python 3.14, Django 6.1 | Mature, with admin, ORM, migrations, forms and security built in. |
| Database | PostgreSQL | Transactions and row locks (card numbering, reordering), JSON for custom fields, search. |
| Interface | Django templates + HTMX + hand-written JavaScript | A single application to install, fast pages, no front-end build step. |
| Sign-in | django-allauth (email and password) | Sign-up, password reset and email verification out of the box; social login (Microsoft, Google, OIDC) is only a matter of configuration in phase 5. |
| Configuration | Environment variables (`python-decouple`, `DATABASE_URL`) | The twelve-factor pattern, easy on any host. |
| Static files | whitenoise | No separate web server needed to get started. |
| Translations | Django's i18n: `{% translate %}` and `gettext` in the code, catalogs in `locale/`, date formats in `config/formatos/` | The language comes from the switch in the top bar (a cookie) or from the browser. Stored data is never translated: events keep field names and statuses as codes, and the screen shows them in the reader's language. |
| Deployment | `Dockerfile` and `compose.yaml` (PostgreSQL, the app, and Caddy for HTTPS) | Self-hosting in a few commands, and CI boots the same setup a server would. |
| Queue and scheduling *(phase 2)* | `django.tasks` (Django's tasks API) with a backend that stores jobs in PostgreSQL | Delayed automations need scheduling; using the database avoids requiring Redis. |
| Real time *(phase 6)* | First, periodic refresh through HTMX; later, Server-Sent Events | Starts simple and needs no extra infrastructure. |
| Files *(phase 3)* | `django-storages` (S3 or compatible, such as MinIO), or local disk | Works both self-hosted and in the cloud. |
| API *(phase 5)* | REST with per-organization tokens and signed (HMAC) outgoing webhooks | For the mobile app, integrations and BI tools. |

## Reports (phase 4)

The reports come from the move `Eventos` (link, move, unlink), which store the flow, the source column, the target column and the moment:

- **Lead time:** from entering the flow until reaching a column of the done type.
- **Cycle time per column:** the time between entering and leaving each column, compared to the column's expected time.
- **Throughput:** cards finished per period.
- **WIP:** cards in each column, compared to the limit.
- **Rankings:** by lead, member and tag.

## Roadmap

1. **Core (done):** organizations and members; flows with columns (type, WIP limit, expected time); cards with number, description, lead, team, tags, due date, status, parent card and privacy; one card in several flows; kanban board with drag and drop and filters; tasks; timeline with comments; personal dashboard; card search.
2. **Automations:** per-column rules (trigger, delay, conditions, and actions such as linking to another flow, changing the status, adding tags and tasks, setting the lead, creating a child card), color signals (due date, time in the column, time without activity), custom fields, recurring tasks and task groups, description versions.
3. **Relationships:** contacts and contact groups; forms that create cards; organization and card files; calendar and events; email invitations and notifications; emails to the card's contacts.
4. **Reports:** the metrics above, flow report, CSV and Excel export, Gantt view.
5. **Integrations:** REST API, tokens, webhooks; social login (Microsoft, Google, OIDC); access profiles; data import.
6. **Portal and mobile:** client portal with a feed and the organization's branding; installable app (PWA) and, later, native apps; real-time updates.

Done in parallel with phase 1: the Docker image and `docker compose` for self-hosting.
