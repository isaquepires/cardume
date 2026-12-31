<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/cardume-logo.png">
    <img src="docs/images/cardume-logo.png" alt="Cardume" width="290">
  </picture>
</p>

<p align="center"><strong>English</strong> | <a href="README.pt-BR.md">Português</a></p>

<p align="center">Open-source, self-hosted work management for teams, built around <strong>flows</strong>.</p>

<p align="center"><em>"Vibe coded, like fish in a river: it just goes with the flow."</em></p>

![The Sales flow board, beside the menu with the flows by category: each column is a stage, and the "Proposal sent" column is yellow because it holds 4 cards against a limit of 3. Under the names of the last two columns is the total of their proposals. Cards that need attention are yellow and those that need action are red, with the reason written on them: overdue, idle for 8 days, due in 2 days. Each card shows its people and due date on top, its proposal value, a custom field of this flow, its contacts and its tags; one is marked as waiting, and some have a cover picture](docs/images/board.png)

In Cardume, every project, client, ticket or request is a **card**, and the same card can live in **several flows at once**: a client's project moves through the sales flow, the production flow and the billing flow, each at its own stage, with no copies. Everything that happens to a card is kept in its timeline.

The interface is in Brazilian Portuguese and English. It follows the browser's language, and each person can switch it in the account menu.

> Status: **phases 1 to 6 done, native apps left for later**: a core with access profiles, an audit log and data subject requests, and on top of it automations, color signals, custom fields, recurring tasks, description versions, flow templates, a list view and bulk actions. Phase 3 added contacts, forms, files, the calendar, email invitations, email notifications, emails to a card's contacts and a service inbox. Phase 4 brought a report for each flow, time tracking on cards, Excel downloads, a Gantt view and dashboards of metrics. Phase 5, integrations, added a REST API, signed webhooks, sign-in with company accounts, people coming and going with the company's directory, data import from spreadsheets and Trello, and WhatsApp. Phase 6 added a portal for your clients, an app each person can install and pages that update by themselves. It is already usable by a small team (see the [roadmap](docs/ARCHITECTURE.md#roadmap)).

## Features

- **Organizations** with **access profiles**: admin, member and guest come built in, and admins create their own by ticking what each profile may do. Admins add people by email: whoever has no account yet, or never confirmed its email, gets an **invitation** by email, valid for 14 days. People can be put together in **teams**: a private flow opens to a whole team and follows who joins or leaves it, a team joins a card at once, and `@Design` in a comment calls everyone on it. An **audit log** shows admins who changed people, profiles, settings and flows.
- **Flows** as kanban boards, public or private, with intake, in-progress and done columns, **WIP limits** (the column fills up like a water level and turns yellow once it goes over the limit) and an **expected time** per column (a card gets a warning when it stays too long). A column can also have someone in charge, who is told when a card arrives, and **instructions** that open at its top and on its cards' pages. A board stays quick with years of delivered cards: each column shows the ones that matter now, and the older ones are a click away.
- **Cards** with a sequential number, description, lead, team, tags, due date, status (active, waiting for somebody, done, canceled), parent and child cards, and an option to make a card secret.
- **Copies of a card**, up to ten at a time, with its tasks, people, custom fields and contacts: keep a model card and copy it whenever the same kind of work comes back.
- **One card in several flows**, moved independently in each one.
- **A list view** of each flow: a sortable table with the board's filters, the color signals and the custom fields shown on the board as columns, where you mark cards to move them, add or remove a tag, set the lead or change the status all at once. The cards download as an Excel workbook or as CSV.
- **A Gantt view** of each flow: each card is a bar from its start to its due date, grouped by column, over 5 weeks, 3 months or 6 months, with today marked and the cards' color signals. A card's start and due date change right in the chart.
- **Metrics dashboards** the team builds: numbers of cards with filters (late, due this week, with a tag, led by whoever is looking), cards by column, lead, tag, status or flow, cards finished per week, the lead time and lists of cards, side by side. A dashboard is shared with the organization or kept to oneself, and can start from the suggested metrics for a flow. Each person sees the numbers of the cards they may see.
- **Drag and drop** on the board, and from the keyboard too (Alt + arrow keys), with filters by text, tag, lead, status and due date. A set of filters can be **saved** with a name, for yourself or for everyone who sees the flow.
- **Live updates:** a board, list, Gantt view or card left open shows what other people change within a few seconds, without reloading the page or touching what you are writing.
- **Tasks** with a description, assignee, due date (and time, if it matters), priority and tags, inside a card (in named groups, each with its progress) or on their own and private if you want, plus a "My tasks" page (overdue, today, upcoming). A task can be a **delivery milestone**, with a diamond on the card, the calendar and the Gantt view, and one that grew becomes a card, with what it already had. Mark several to complete them or change their due date, assignee, priority or tags at once.
- A **timeline** on every card, with comments and an automatic record of each change: creation, moves, flow links, status, edits and tasks. In a comment, an @ calls people by name, with suggestions while you type; a comment can be edited or deleted.
- **Links and simple formatting** in descriptions, comments and messages: links are clickable, and `*bold*`, `_italics_`, `~strikethrough~` and lists work as in chat apps.
- A **side menu** with the flows by category, each with its color, and your favorites on top.
- A personal **dashboard**, and one **search** for flows, cards, tasks, contacts, files and events, that needs no accents or exact phrases.
- The whole interface in **Portuguese and English**, dates included, ready for more languages.
- **White-label:** your product name, color and logo for the whole installation, and each organization's own color, logo and domain, with automatic HTTPS.
- **Your own words:** each organization can call its cards and flows what its work calls them (tickets, deals, candidates; pipelines), in Portuguese and English, on every screen.
- **Automations** on the columns of each flow: when a card enters, leaves, has a given task done or all of them, right away or after a wait (which can count only your working hours), and if the conditions hold, Cardume moves it, puts it in another flow, changes its status, due date or tags, sets the lead and the team, makes it secret, creates tasks or a child card, or takes it out of the flow. A column can be closed to people, so that only automations, forms and emails put cards in it. With the other modules on, Cardume also fills in custom fields, puts a contact on the card, emails the card's contacts, writes to them in the client portal and puts a ready-made group of tasks on the card. Every run shows in the card's timeline and in the flow's automation history.
- **Color signals** on the board: a card turns yellow when its due date is near or it has been idle for a few days, and red when it is overdue, idle for longer or far over the column's expected time, with the reason written on it. Each flow sets its own limits.
- **Custom fields** per flow: short or long text, number, date, one or several choices from a list, yes or no, link or a person. They are filled on the card page, every change goes to the timeline, and the ones you mark show on the board. A number can be added up at the top of each column: the value of the open proposals, for one.
- **Recurring tasks:** a task can repeat every day, week, month or year; when it is completed, the next one is created with the next due date.
- **Description history:** every change to a card's description is kept, with who changed it and when; you see what changed and can go back to an earlier text.
- **Use kits:** one choice sets an organization up for a kind of work (communication agency, customer support, sales, content team, hiring, or just tasks): it turns on the modules that work needs, can turn off the others, and creates its tags and flows, ready with columns, custom fields, automations and color signals.
- **Flow templates:** start a flow from a ready-made one or from one of your own; a template keeps the columns, limits and expected times and also the flow's custom fields, automations and color signal limits. Ready-made groups of tasks work the same way inside a card: keep a briefing's or a delivery's tasks once and add them all with one click.
- **Only what you use:** each organization can turn off core features it does not need (the list view, one card in several flows, child cards, task groups, bulk actions on tasks, tags on tasks, delivery milestones, turning tasks into cards, private tasks, secret cards), so its screens stay simple.
- **Contacts:** clients, suppliers and partners, people and companies, in groups, with the fields your business needs, and linked to cards; each contact's page gathers all their cards and emails, each card emails its contacts and keeps the conversation, and a contact's data can be downloaded or deleted when the person asks.
- **Forms:** pages with questions, public or for your team, whose answers become cards in a flow, like a quote request. People can attach files, and the answers can create the contact and fill in the card's custom fields. Download them all as Excel or CSV. Protected against robots without tracking anyone.
- **Files** on cards and of the organization, kept in the database with everything else, so one backup holds it all; a size limit per file and a storage quota per organization. A card's picture can go on its face on the board.
- **Calendar:** events of a card or of the team, private if need be, on a month calendar with the due dates of cards and tasks; anyone follows theirs in Google Calendar, Outlook or on their phone through a private link.
- **Service inbox:** an email address for the organization; each new conversation becomes a card in the column you choose, with the sender as a contact, and the replies, both ways, stay on the card.
- **WhatsApp:** your company's number on Meta's official platform, with an app of your own there. Each new conversation becomes a card, the team answers from the card's page and sees whether the message was delivered and read, and the photos and documents people send go into the card's files. Outside the 24 hours WhatsApp gives for free answers, it sends the templates Meta approved. Meta charges for the messages. It starts turned off. See [the setup guide](docs/WHATSAPP.md).
- **Client portal:** your clients follow the work done for them on a page with your brand, with no password: they type their email and get a link to sign in. They see only the cards you publish for them, with the title, text, stage and due date you choose to show, talk to the team about each one, exchange files and make requests, which become cards. New messages reach them by email. It starts turned off; the agency and customer support kits turn it on. See [how it works](docs/ARCHITECTURE.md#client-portal).
- **App on the phone:** each person can install the organization's Cardume on a phone or computer, straight from the browser, with the organization's name, color and icon. See [how it works](docs/ARCHITECTURE.md#installable-app).
- **Notifications**, under a bell at the top of every page and by email: people hear when someone gives them a task, makes them a card's lead or adds them to its team, calls them with an @, comments on the cards they take part in, moves the cards they lead or adds them to an event. By email, what happens close together comes in a single message, without what they have already seen, in each person's language. Each person chooses what they get in each place.
- **Reports:** each flow's report shows how many cards finish per week or month, the lead time (median and the time 85% of cards finish within), the time cards spend in each column against its expected time, the cards in each column against its WIP limit, and the same numbers by lead, team member and tag, for the last 30, 90 or 365 days or the dates you choose. The cards behind it download as an Excel workbook or as CSV.
- **Time tracking:** each person records the time they worked on a card, typed as `1h30` or `45min` or with a timer that runs while they work, and a card can have expected hours. Each person has a weekly timesheet, and admins see the team's hours by card and by person and download them as Excel or CSV. It starts turned off; the agency and customer support kits turn it on.
- **A REST API** for other systems (a spreadsheet, an ERP, a script, a BI tool) to read and change the flows, cards, comments and tasks. Each person creates their own access keys, read-only if they want, which act with their access and can be revoked at any time; admins see every key of the organization. It starts turned off. See the [API reference](docs/API.md).
- **Webhooks** tell other systems when a card is created, edited, moved or commented on, changes status, or gets or completes a task: Cardume sends a POST signed with a secret (HMAC-SHA256) to the address you give, for every flow or one of them. Failed deliveries are tried again for about two days, and a webhook whose deliveries keep failing turns itself off. Its page shows the latest deliveries, sends a test and sends a failed one again. Only public HTTPS addresses are accepted. It starts turned off. See [Webhooks](docs/API.md#webhooks).
- **Sign-in with the company's account:** people come in with their Google Workspace or Microsoft Entra ID account, or one from another OpenID Connect or SAML provider, without another password. The organization proves its email domain with a DNS record, tests the provider before turning it on, and may require it from its people or let them join without an invitation. It starts turned off. See [the setup guide](docs/SSO.md).
- **The company's directory:** Microsoft Entra ID, Okta or another directory that speaks SCIM 2.0 brings people into the organization, keeps their name and email up to date, gives them an access profile through its groups, and takes them out when they leave the company. It only reaches people whose email is in a domain the organization proved to own, and never makes anyone an admin. It starts turned off. See [the setup guide](docs/SCIM.md).
- **Data import:** cards come in from a spreadsheet (Excel or CSV, from any tool) or a Trello board, with its lists, checklists, labels and comments, into a new flow or one you already have. Cardume guesses where each column goes, custom fields included, and shows what it will create and what it did not understand before saving anything. Nobody is notified, automations do not run, and an import can be undone: the cards nobody has used since go away. Contacts come in the same way, from a spreadsheet or from what Google Contacts and Outlook export.
- **Modules:** optional features plug into a small core; each organization turns them on or off, and the ones about flows (custom fields, automations, color signals, reports, time tracking, the Gantt view) can also be turned off in a single flow. Automations, color signals, custom fields, recurring tasks, description versions, flow templates with use kits, reports, time tracking, the Gantt view, metrics dashboards, the API, webhooks, company sign-in, the company directory, data import, WhatsApp, the client portal, the installable app and live updates are the first ones.
- **Your data, your call (LGPD, GDPR):** anyone downloads everything Cardume keeps about them, or deletes their account, from My account.

## Screenshots

These screens use the made-up data from `manage.py criar_exemplo --idioma en`.

**The same card in another flow.** The Production flow holds some of the same cards as the Sales flow, each at its own stage. Card #3 is red because it has been in the "Client review" column for 5 days, more than twice the 48 hours expected there. The "Approved by the client" line is a custom field of this flow.

![The Production flow board with four columns, from Briefing to Delivered: Client review has an owner and instructions to open, one card is due in 2 days and one is far over its expected time](docs/images/production.png)

**The list view.** The same Sales flow as a table that sorts by any column, with the color signals and the proposal value. Marked cards can be moved, tagged, given a lead or a status at once, and the list downloads as Excel or CSV.

![The Sales flow as a list: a table of cards with column, status, lead, due date, tasks, tags, proposal value and signals, under a bar of bulk actions and the download links](docs/images/list.png)

**The card page.** The people, due date, status, delivery milestones and flows on top, and the tasks in groups below. The conversation stays alongside: comments and every recorded change, including the emails with the client, or the comments only.

![The page of card #1: its lead, team, due date and status, a delivery milestone with its time, the two flows it belongs to, the tasks in two groups, and beside them the timeline, with a box for a new comment and a comment from Bia Lima](docs/images/card.png)

Under the tasks are the details, each from a module that can be turned off: the card's events and files, the custom fields of each flow, its child cards, contacts, hours and client portal.

![The details of card #1: the briefing on the calendar, the custom fields of each flow, 54 of its 60 expected hours with a timer running, a child card, two files, one of them the cover picture, its contacts with a link to their 2 emails, and the latest message on the client portal](docs/images/card-details.png)

**A contact.** The bakery's page: the fields the agency keeps about its clients, its person, the cards about it with their flows, the emails with it, the latest lines of their timelines, and downloading or deleting the contact's data when the person asks.

![The page of the contact Warm Loaf Bakery: its industry and the end of its contract, its person, its card, its two emails, the history of that card and the personal data panel](docs/images/contact.png)

**Emails with the contacts.** Card #1's conversation with the bakery: the agency's email, written on the card, and Marta's reply, which the service inbox brought back to the same card.

![The emails of card #1: the agency's email to Marta Lopes and her reply, marked as received](docs/images/emails.png)

**The client portal.** What Marta, from the bakery, sees after signing in with a link: her project with its stage and due date, and the latest news about it.

![The agency's client portal as Marta Lopes sees it: the bakery's new website, in the Design stage, and the updates beside it, with her answer and the team's message](docs/images/portal.png)

**The dashboard.** What needs the person now comes first: the overdue tasks and today's. Then the upcoming ones (the domain renewal repeats every year), the cards they are on with the flow and column of each, their calendar, and their hours with the timer running on card #1.

![Dashboard with one overdue task and two for today on top, then the upcoming tasks, the person's cards, their calendar and their hours with a running timer](docs/images/dashboard.png)

**The calendar.** The month's events, of cards or of the team (the dentist is a private one), with the due dates of cards and tasks and the delivery milestones. Anyone follows theirs in Google Calendar, Outlook or on their phone.

![The December calendar: events such as the team meeting and the briefing with the bakery, the due dates of cards and tasks, a delivery milestone, and today marked](docs/images/calendar.png)

**Automations.** Each column's rules, in plain words, and what they did. Here a card moves to Design when the client approves its briefing, and after two working days in Client review its lead gets a task to chase the feedback.

![The Production flow's automations: a rule on the Briefing column that waits for a task, a rule on the Client review column that counts working time, and the run that moved card #9 to Design](docs/images/automations.png)

**Reports.** The Sales flow over the last 90 days: 13 cards won, a median lead time of 12 days, and how many were won each week. Below, the time cards spend in each column against its expected time, and the cards in each column now: Proposal sent is over its limit of 3. Further down, the same numbers by lead, team member and tag, and the cards download as Excel or CSV.

![The Sales flow report: cards finished per week over 90 days, the median lead time of 12 days, the time in each column with the expected time of Meeting booked, and Proposal sent over its WIP limit](docs/images/report.png)

**Timesheet.** Bia's week: the hours on each card, day by day, with today marked. Each person sees their own; admins pick anyone's, and the team's hours sum them up by card and by person for a period.

![Bia Lima's timesheet for the week: 14 hours on card #1 over four days and 1 hour on card #9, 15 hours in all, with each entry listed below](docs/images/timesheet.png)

**The Gantt view.** Production over five weeks: each card is a bar from its start to its due date, under the column it is in, with today marked. #1 is yellow, due in 2 days, and its diamond is a delivery milestone; #3 is red, far over the time expected in Client review. A card's dates change right there, under "Dates".

![The Production flow as a Gantt chart over five weeks, from December 21 to January 24: the bars of cards #11, #1 and #3 grouped by column, a milestone on #1's bar, and a line on today](docs/images/gantt.png)

**Metrics dashboards.** The agency's shared dashboard: late cards, open proposals, the production lead time, projects delivered per week, production by column, cards by lead and what is due in the next 7 days. Anyone can build their own, and a new dashboard can start from the metrics suggested for a flow.

![The Agency overview dashboard: numbers of late cards and open proposals, the production lead time of 8.5 days, a chart of projects delivered per week, bars of cards by column and by lead, and a list of cards due in the next 7 days](docs/images/metrics.png)

**Use kits.** One choice sets the organization up for a kind of work: it turns on the modules that work needs and creates its flows, ready with columns, custom fields, automations and color signals. Applying one is an admin's choice and leaves the existing flows alone.

![The use kits page: communication agency, customer support, sales and content team, each with the modules it turns on, its flows and their columns, and its tags](docs/images/kits.png)

**On a phone.** The columns scroll sideways and the menu opens from a button.

<img src="docs/images/phone.png" alt="The Sales flow board on a phone screen" width="320">

## Running it

You need Python 3.14 or 3.15 and PostgreSQL.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env    # fill in SECRET_KEY, set DEBUG=True and adjust DATABASE_URL
createdb cardume
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
```

Open http://localhost:8000, then create your account and your organization.

To explore with made-up data (an agency with two flows, cards, tasks, custom fields, automations and four people), run `.venv/bin/python manage.py criar_exemplo` (add `--idioma en` for names in English) and go to `/o/exemplo/`. The command only works with `DEBUG=True` and tells you which account to sign in with.

### With Docker Compose

The shortest way to put Cardume on a server; [docs/SERVER.md](docs/SERVER.md) goes step by step from an empty one, with the DNS, the firewall and the first account. `compose.yaml` starts PostgreSQL, Cardume (which applies its migrations on startup), its worker (which runs the automations that wait, sends the notification emails and reads the service inbox) and, with `--profile https`, [Caddy](https://caddyserver.com), which gets and renews the HTTPS certificate on its own.

```bash
git clone https://github.com/isaquepires/cardume.git
cd cardume
cp .env.example .env
```

This follows `main`, which changes as the work goes on. To stay on a fixed version, pick one from the [releases](https://github.com/isaquepires/cardume/releases) and run `git checkout v0.5.0` (with its name) before going on.

`sh deploy/preparar.sh cardume.example.com` (with your address, instead of the `cp`) fills in everything below but the email, with sign-up by invitation only. By hand, in `.env`:

- `SECRET_KEY` and `SENHA_DO_BANCO` (the database password): generate each one with `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`.
- `ALLOWED_HOSTS` and `DOMINIO`: your domain, which must already point to the server, with ports 80 and 443 open.
- `ACESSO_POR_HTTPS=True` and `PROXY_COM_HTTPS=True`.
- `ENDERECO_DO_SITE`: `https://` and your domain, for the links in the notification emails.
- SMTP email, as in the list below, and the `CAIXA_*` variables if you want the service inbox.

Then:

```bash
docker compose --profile https up -d --build
```

Without `--profile https`, Cardume listens only on http://127.0.0.1:8000, for setups that already have a proxy in front. Day to day:

| To | Run |
|---|---|
| Update, following `main` | `git pull && docker compose --profile https up -d --build` |
| Update to another release | `git fetch --tags && git checkout v0.5.0 && docker compose --profile https up -d --build`, with the new version's name |
| Follow the logs | `docker compose logs -f app trabalhador` |
| Back up the database | `docker compose exec -T banco pg_dump -U cardume --format=custom cardume > cardume.dump` (restoring, scheduling and what else to keep: [docs/BACKUP.md](docs/BACKUP.md)) |

Back up before updating: the migrations change the database as Cardume starts, and going back to an older version means restoring the backup. The database lives in the `cardume_banco` volume, which survives updates and `docker compose down` (but not `down --volumes`).

### Production without Docker

- `DEBUG=False`, a long `SECRET_KEY`, `ALLOWED_HOSTS` with your domain and `ACESSO_POR_HTTPS=True` (plus `PROXY_COM_HTTPS=True` and `CSRF_TRUSTED_ORIGINS` when a TLS proxy sits in front).
- SMTP email (`EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` and the `EMAIL_*` variables), for sign-up, password resets, invitations and the client portal, where a link sent by email is the way in.
- `python manage.py collectstatic` before starting, and the server with `gunicorn config.wsgi`.
- The worker, `python manage.py trabalhador`, always running beside the server (systemd, supervisor...): it carries out the automations that wait, sends the notification emails and the client portal's, and reads the service inbox.
- `ENDERECO_DO_SITE` with the site's address (`https://` and your domain), for the links in the emails the worker sends.
- For the service inbox, a mailbox that takes plus addressing (most do, Gmail and Microsoft 365 included): `CAIXA_ENDERECO` with its address and `CAIXA_IMAP_SERVIDOR`, `CAIXA_IMAP_USUARIO` and `CAIXA_IMAP_SENHA` (an app password, where the provider has them); the worker reads it every 2 minutes. Each organization gets its own address on it. Without these, the inbox page says it is not set up and everything else works.
- For WhatsApp, nothing beyond HTTPS, `ENDERECO_DO_SITE` and the worker: each organization connects its own number, as in [docs/WHATSAPP.md](docs/WHATSAPP.md).
- Check everything with `python manage.py check --deploy --fail-level WARNING`.
- Back up the database every day: see [docs/BACKUP.md](docs/BACKUP.md). [SECURITY.md](SECURITY.md) has a short checklist for running Cardume safely.

### Your brand and your modules

- `MARCA_NOME`, `MARCA_COR` and `MARCA_LOGO` give the installation your product's name, main color and icon. Each organization's admins can set their own name, color and logo in **Settings**.
- `CODIGO_FONTE` is the address of the source code, linked in the footer of every page. If you change the code, point it to your repository: the AGPL requires offering the source to everyone who uses your version over the network.
- `DOMINIOS_PROPRIOS=True` lets an organization answer at its own address, with its brand from the sign-in page on. Point the domain's DNS at the server, set it on the organization in the admin (`/admin/`) and, with Caddy (`--profile https`), its HTTPS certificate comes on the first visit. Keep your own hosts in `ALLOWED_HOSTS`: the others are only accepted if an organization owns them.
- `CADASTRO_ABERTO` (`True` by default): `False` lets only people invited to an organization create an account. Make the first one on the server, with `python manage.py createsuperuser`.
- `MODULOS` lists the installation's modules; empty, it means the ones that come with Cardume (today, the calendar, files, the service inbox, automations, color signals, contacts, custom fields, forms, notifications, recurring tasks, reports, time tracking, the Gantt view, metrics dashboards, the REST API, webhooks, company sign-in, the company directory, data import, WhatsApp, the client portal, the installable app, live updates, description versions and flow templates), and `nenhum` leaves only the core. Each organization's admins turn them on or off in **Settings**. See [Modules](docs/ARCHITECTURE.md#modules) to write your own.
- **Plans:** to offer different packages, create plans in the admin, each with the modules it includes, and put organizations on them. An organization without a plan can use every installed module; the default plan, if you mark one, goes to new organizations.
- `ARQUIVOS_COTA_MB` (1024 by default) is how much each organization may store in files, and `ARQUIVOS_TAMANHO_MAXIMO_MB` (20) the largest file. A plan can give its organizations another quota. Files live in the database, so they go into its backup.
- `WEBHOOKS_REDE_INTERNA` (`False` by default): `True` lets webhooks call addresses of your internal network, over HTTP too, for integrating with your own systems. Without it, they call only public HTTPS addresses.
- `SSO_REDE_INTERNA` (`False` by default): the same for the companies' sign-in providers, when one only exists on your internal network.
- `WHATSAPP_API` is the address of Meta's API, with its version (`https://graph.facebook.com/v27.0`). Change it to move to a newer version, or to a server of your own for tests.
- `AOVIVO_SEGUNDOS` (5 by default, 2 at least) is how often, in seconds, an open board or card asks the server whether it changed. A larger number asks less of the server and shows other people's changes later.

You may run Cardume under another name; keep the license notices and the source code link, and don't present a modified version as the official Cardume.

## Tests

```bash
.venv/bin/python manage.py test
.venv/bin/ruff check .
```

The tests create and drop their own database, so the database user needs permission to create databases. On every pull request, GitHub Actions runs the dependency checks (`pip check`, `pip-audit`), `ruff`, the migration and deployment checks, and the tests with at least 95% coverage, against a real PostgreSQL, with the built-in modules and with the core alone. It also brings up `compose.yaml` as a server would and checks that Cardume answers.

## Architecture

A modular Django monolith with PostgreSQL, server-rendered pages with HTMX and a small hand-written JavaScript file for the board. Every state change goes through the services (`trabalho/servicos.py`), which write the timeline and fire domain signals; the automations and the webhooks listen to those signals; the reports are rebuilt from the timeline.

Names in the code are in Portuguese, like the interface; the [glossary](docs/ARCHITECTURE.md#glossary) translates them. Comments and documentation are in English.

| Folder | What's inside |
|---|---|
| `contas/` | The user, with email sign-in (django-allauth), and their own data: export and erasure (`servicos.py`) |
| `modulos/` | The module registry: installation, per-organization switches, routes, menu items, panels, the search across modules, what custom fields have in common, and the worker (`manage.py trabalhador`) |
| `automacoes/` | The automations module: rules on columns, the engine (`motor.py`) and its pages |
| `sinalizacao/` | The color signals module: when cards turn yellow or red, and each flow's limits |
| `campos/` | The custom fields module: each flow's fields, the cards' values and what the board shows |
| `recorrencia/` | The recurring tasks module: repeat rules and the next occurrence on completion |
| `agenda/` | The calendar module: events, the month page and the subscription address |
| `arquivos/` | The files module: uploads, downloads and the storage quota |
| `notificacoes/` | The notifications module: the list under the bell, the single email per person and each person's choices |
| `formularios/` | The forms module: questions, the public page and the cards answers become |
| `atendimento/` | The service inbox module: reading the mailbox, new conversations as cards and replies on theirs |
| `contatos/` | The contacts module: people and companies, their groups and custom fields, their links to cards and the cards' emails to them |
| `relatorios/` | The reports module: the metrics rebuilt from the timeline (`metricas.py`), each flow's report page and its download |
| `indicadores/` | The metrics dashboards module: dashboards and their metrics, and computing them (`calculo.py`) |
| `api/` | The REST API module: access keys and their pages, checking each request (`acesso.py`) and the addresses of version 1 (`v1.py`) |
| `webhooks/` | The webhooks module: the events it sends (`eventos.py`), signing and sending them with new attempts (`entrega.py`) and where a webhook may point (`destino.py`) |
| `sso/` | The company sign-in module: proving a domain (`dominios.py`), the conversation with the provider (`oidc.py`, `saml.py`) and who comes in (`servicos.py`) |
| `cronograma/` | The Gantt view module: each card's planned start, the chart (`grafico.py`) and changing a card's dates |
| `whatsapp/` | The WhatsApp module: what Meta tells (`recebimento.py`), writing to people (`envio.py`), the approved templates (`prontos.py`), the files people send (`midias.py`) and the calls to Meta (`grafo.py`) |
| `portal/` | The client portal module: contacts signing in (`acesso.py`), the pages they see (`views_do_portal.py`), what is news to them (`novidades.py`), and publishing, conversations, requests and emails (`servicos.py`) |
| `aplicativo/` | The installable app module: the manifest (`servicos.py`), the icons (`icones.py`) and the service worker (`templates/aplicativo/trabalhador.js`) |
| `aovivo/` | The live updates module: what changed and when (`mudancas.py`) and the script that brings an open page up to date (`static/aovivo/aovivo.js`) |
| `diretorio/` | The company directory module: SCIM's messages (`protocolo.py`), the service directories call (`scim.py`) and what they do to the organization's people (`servicos.py`) |
| `importacao/` | The data import module: reading spreadsheets and Trello boards (`leitura.py`), where each column goes and what will be created (`plano.py`), creating and undoing (`servicos.py`), and the same for what other modules bring, such as contacts (`outros.py`) |
| `horas/` | The time tracking module: entries, the timer, expected hours, the timesheet (`folha.py`), the team's hours and their download |
| `versoes/` | The description versions module: each text of a card's description, the changes and going back |
| `modelos/` | The flow templates module: the built-in templates, the organization's own and creating flows from them |
| `organizacoes/` | Organizations, members, access profiles (`permissoes.py`), access control (`acesso.py`), the audit log (`auditoria.py`) and the brand (`marca.py`) |
| `trabalho/` | Flows, columns, cards, flow links, tasks, tags and the timeline |
| `locale/` | The translations of the interface (the texts are written in Portuguese in the code) |
| `deploy/` | The container entrypoint and the Caddyfile, used by the `Dockerfile` and `compose.yaml`, and `preparar.sh`, which writes a new server's `.env` |
| `docs/ARCHITECTURE.md` | Concepts, decisions, the roadmap and a glossary of the Portuguese names in the code |
| `docs/BACKUP.md` | Backing up and restoring an installation |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Ideas and bug reports are welcome in the repository's issues; security problems go privately, as [SECURITY.md](SECURITY.md) explains.

## License

[GNU Affero General Public License v3.0](LICENSE) or later. You may use, study, change and redistribute Cardume; if you offer a modified version as a service over a network, you must make its source code available to its users.
