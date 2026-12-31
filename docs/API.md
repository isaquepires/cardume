# REST API

Cardume has a REST API so other systems (a spreadsheet, an ERP, a script, a BI tool) can read and change the work of an organization: its flows, cards, comments and tasks. It speaks JSON, and its changes go through the same services as the pages, so they write the same lines in the card's timeline, notify the same people and set off the same automations.

To be told when something changes instead of asking, use [webhooks](#webhooks).

Field names and parameters are in Portuguese, the same as in the code; the [glossary](ARCHITECTURE.md#glossary) translates them.

## Getting started

1. An admin turns on the **API** module in **Settings → Modules**. It starts turned off.
2. Each person creates their keys under **API keys**, in the account menu. A key belongs to one person in one organization and acts with that person's access: it sees and changes only what they could on the pages. A key can be **read-only**, and it lasts 30 days, 90 days, a year or until revoked.
3. The key is shown once, when it is created. Keep it like a password. Cardume stores only a hash of it, so a lost key cannot be recovered: revoke it and create another.

Admins see every key of the organization on the same page and can revoke any of them. A key stops working when it is revoked or expires, when its person leaves the organization (their keys there are deleted) or loses the "Create API keys and use the API" permission, and while the module is off.

## Requests

The base address is shown on the API keys page:

```
https://<your Cardume>/o/<organization>/api/v1/
```

Every address ends with `/`. Send the key in the `Authorization` header; the API ignores the browser's session, so a page on another site cannot use someone's sign-in to call it:

```
curl -H "Authorization: Bearer cdm_..." https://<your Cardume>/o/<organization>/api/v1/cards/
```

Writes take a JSON object in the body, with `Content-Type: application/json`:

```
curl -X POST -H "Authorization: Bearer cdm_..." -H "Content-Type: application/json" \
  -d '{"titulo": "Quote request", "coluna": 12}' \
  https://<your Cardume>/o/<organization>/api/v1/cards/
```

- **Dates** are `YYYY-MM-DD`. Moments come in UTC, in ISO 8601, such as `2027-01-15T17:30:00.123Z`; a moment you send (`atualizados_desde`) without a time zone is taken in the installation's.
- **People** are their ids, from [`/pessoas/`](#people); **tags**, columns and flows too.
- **Messages** come in English or Portuguese, from the `Accept-Language` header, and say the organization's own words for "card" and "flow".
- **Limit:** 120 requests a minute per key. Past it, the answer is `429` with `Retry-After: 60`.

## Answers

Lists come in pages:

```json
{
  "resultados": [ ... ],
  "total": 132,
  "pagina": 1,
  "paginas": 3,
  "proxima": "https://.../api/v1/cards/?pagina=2",
  "anterior": null
}
```

`pagina` picks the page and `por_pagina` its size (50 by default, 100 at most). Pages are counted on each request, so a list that changes while it is read may repeat or skip an item: to keep a copy in sync, read the cards changed since the last read with `atualizados_desde`.

Errors have a stable code, for programs, and a message, for people:

```json
{"erro": {"codigo": "dados_invalidos", "mensagem": "Check the fields.", "campos": {"lider": ["Select a valid choice."]}}}
```

| Status | Codes |
|---|---|
| 400 | `json_invalido`, `campos_desconhecidos`, `dados_invalidos` (with `campos`), `parametro_invalido`, `recurso_desligado` (the feature is turned off in the organization), `fora_do_fluxo` |
| 401 | `chave_ausente`, `chave_invalida` (invalid, expired, revoked or of another organization) |
| 403 | `sem_permissao` (the person's access profile does not allow it), `somente_leitura` |
| 404 | `nao_encontrado` (or not visible to the person), `pagina_inexistente`, `modulo_desligado` |
| 405 | `metodo_nao_permitido`, with the accepted methods in `Allow` |
| 429 | `limite_excedido` |

## Addresses

| Method and address | What it does | Needs |
|---|---|---|
| `GET /` | The organization, the key's person, the key and the person's permissions | |
| `GET /fluxos/` | The flows the person sees, with their category (`categoria`), color (`cor`) and columns; `?arquivados=1` includes archived ones | |
| `GET /fluxos/{id}/` | One flow | |
| `GET /cards/` | The cards the person sees, most recently changed first | |
| `POST /cards/` | Creates a card | `cards.criar`; `cards.editar` for fields other than the title and description |
| `GET /cards/{numero}/` | One card, by its number | |
| `PATCH /cards/{numero}/` | Changes the fields sent | `cards.editar` |
| `DELETE /cards/{numero}/` | Deletes the card for good, with everything in it; answers `204`, without a body | `cards.apagar`, or having created it, while nobody else has done anything in it |
| `POST /cards/{numero}/duplicar/` | Creates a copy of the card | `cards.criar` and `cards.editar` |
| `POST /cards/{numero}/mover/` | Moves the card in one of its flows | `cards.editar` |
| `GET /cards/{numero}/comentarios/` | The card's comments, oldest first | |
| `POST /cards/{numero}/comentarios/` | Comments on the card | `cards.comentar` |
| `GET /cards/{numero}/comentarios/{id}/` | One comment | |
| `PATCH /cards/{numero}/comentarios/{id}/` | Changes its text | being its author |
| `DELETE /cards/{numero}/comentarios/{id}/` | Deletes it for good; answers `204`, without a body | being its author or an admin |
| `GET /cards/{numero}/tarefas/` | The card's tasks the person sees, open ones first | |
| `POST /cards/{numero}/tarefas/` | Creates a task on the card | `tarefas.gerenciar` |
| `GET /tarefas/` | The tasks the person sees | |
| `GET /tarefas/{id}/` | One task | |
| `PATCH /tarefas/{id}/` | Changes the fields sent, completes or reopens it | having created it, or `tarefas.gerenciar`; for `concluida`, being its assignee, or `tarefas.gerenciar` |
| `DELETE /tarefas/{id}/` | Deletes the task for good; answers `204`, without a body | having created it, or `tarefas.gerenciar` |
| `POST /tarefas/{id}/virar-card/` | Turns an open task into a card, and answers with the card | `cards.criar`, `cards.editar` and having created the task, or `tarefas.gerenciar` |
| `GET /tags/` | The organization's tags | |
| `GET /pessoas/` | The organization's people | |

Every write also needs a key that is not read-only.

### Flows

A flow has `id`, `nome`, `descricao`, `privado`, `arquivado`, `criado_em`, `url` (its board) and `colunas`, in order, each with `id`, `nome`, `tipo` (`entrada`, `andamento` or `finalizado`), `ordem`, `limite_wip` and `tempo_estimado_horas` (`null` when not set), and `sem_entrada_a_mao`: `true` when only automations, forms, emails and imports put cards in it, and so a key cannot, with a 400. `responsavel` is the person in charge of the column (or `null`) and `instrucoes` its instructions, as text.

### Cards

A card has:

| Field | |
|---|---|
| `numero` | Its number in the organization, as on the pages; the addresses use it |
| `titulo`, `descricao` | Title and description |
| `status` | `ativo`, `aguardando` (open, but waiting for somebody), `finalizado` or `cancelado` |
| `prazo` | Due date, or `null` |
| `secreto` | Whether only admins and the people taking part see it |
| `lider`, `equipe` | The lead (`{"id", "nome"}` or `null`) and the team |
| `tags` | Each with `id`, `nome` and `cor` |
| `card_pai` | The parent card's number, or `null` |
| `fluxos` | Where it is: `fluxo`, `fluxo_nome`, `coluna`, `coluna_nome`, `entrou_no_fluxo_em`, `entrou_na_coluna_em`; private flows the person does not see stay out |
| `criado_por`, `criado_em`, `atualizado_em`, `finalizado_em` | |
| `url` | Its page |

`GET /cards/` filters:

| Parameter | |
|---|---|
| `fluxo`, `coluna` | Cards in that flow or column |
| `status` | `ativo`, `aguardando` (open, but waiting for somebody), `finalizado` or `cancelado` |
| `tag` | A tag's id |
| `lider` | A person's id, `eu` (the key's person) or `nenhum` |
| `atualizados_desde` | Changed since this moment (ISO 8601; encode `+` as `%2B`) |
| `busca` | Words in the title, whole or in part, in any order and without accents, or a number, such as `#42` (`%2342`) |

`POST /cards/` takes `titulo` (required), `descricao`, `coluna` (the card goes in at the end of it; without it, the card is in no flow), `card_pai` (a card's number), `prazo`, `lider`, `equipe`, `tags` and `secreto`. `PATCH` takes those same fields but `coluna` and `card_pai`, plus `status`; the fields not sent stay as they are, and `equipe` and `tags` replace the whole list. `secreto` and `card_pai` answer `recurso_desligado` when the organization turned that feature off.

`POST /cards/{numero}/duplicar/` takes, all optional, `titulo` (the original's by default), `coluna` (by default, the copy goes in the same columns as the original), `pessoas` (whether the lead and the team come too; `true` by default), `tarefas` (the tasks, all open; `true` by default) and `prazos` (the due dates; `false` by default). Comments and files are never copied.

`POST /cards/{numero}/mover/` takes `coluna`, which must be in a flow the card is in, and optionally `antes_de`, the number of a card in that column to place it before; without it, the card goes to the end. To put a card in another flow, use the card's page.

### Comments

A comment has `id`, `autor`, `texto`, `mencoes` (the ids of the people its text calls with an @), `quando` and `editado_em` (`null` if its text never changed). Texts come as they were typed, with the marks the pages show as formatting (`*bold*`, `_italics_`). To comment, or to change a comment, send `{"texto": "..."}`. Changing and deleting comments sends no webhook.

### Tasks

A task has `id`, `titulo`, `descricao`, `card` (its number, or `null`), `grupo` (`{"id", "nome"}` or `null`), `responsavel`, `prazo`, `hora` (what time it is due on that day, such as `"14:30"`, or `null`), `prioridade` (1 low, 2 normal, 3 high, 4 urgent), `tags`, `marco` (whether it is a delivery milestone), `privada`, `concluida`, `concluida_em`, `concluida_por`, `criada_por` and `criada_em`.

`GET /tarefas/` filters: `responsavel` (an id, `eu` or `nenhum`), `concluidas` (`0` open, `1` completed), `marcos` (`1` milestones, `0` the other tasks), `card` (a number) and `tag` (a tag's id). `POST /cards/{numero}/tarefas/` takes `titulo` (required), `descricao`, `responsavel`, `prazo`, `hora` (only with a `prazo`; taking the `prazo` out takes it out too), `prioridade` (2 by default), `tags`, `marco`, `privada` and `grupo` (a group of that card). `PATCH /tarefas/{id}/` takes any of those fields and `concluida` (`true` or `false`); a task does not change cards. `POST /tarefas/{id}/virar-card/` takes, both optional, `coluna` (without it, the card is in no flow) and `filho` (whether it becomes a child of the task's card; `true` by default for a task on a card). The title, the description, the tags and the due date go to the card, the assignee becomes its lead, and the task goes.

### People

Each person has `id`, `nome` and `papel` (`admin`, `membro`, `convidado` or `perfil`, a custom profile); admins also get `email`.

## Webhooks

A webhook tells another system when something changes in Cardume, so it does not have to ask the API over and over. Cardume sends a `POST` with a JSON body, signed with a secret, to the address you give.

### Setting one up

1. An admin turns on the **Webhooks** module in **Settings → Modules**. It starts turned off, and turning it on turns on the API module too, which it builds on.
2. In **Settings**, **See the webhooks** → **Create webhook**: a name, the address (`https://` only), the events and, if you want, a flow, so only the events of that flow's cards are sent.
3. Copy the secret shown on the webhook's page to the other system, and use **Send a test** to see a delivery arrive.

Admins manage the webhooks, and so does a custom profile with the "Create, change and delete the organization's webhooks" permission. Creating, changing and deleting a webhook and making a new secret go to the audit log. An organization can have up to 20 webhooks.

### Events

| Event | When | `dados` |
|---|---|---|
| `card.criado` | A card was created | `card` |
| `card.editado` | A card's fields changed | `card`, `campos` (the names of the fields that changed) |
| `card.movido` | A card entered a flow or changed columns | `card`, `fluxo`, `de_coluna` (`null` when it entered the flow), `para_coluna` |
| `card.saiu_do_fluxo` | A card left a flow | `card`, `fluxo`, `de_coluna` |
| `card.status` | A card's status changed | `card`, `de`, `para` (`ativo`, `aguardando`, `finalizado` or `cancelado`) |
| `card.comentado` | Someone commented on a card | `card`, `comentario` |
| `card.apagado` | A card is gone for good | `card` (as it was) |
| `tarefa.criada` | A task was created | `tarefa`, `card` (or `null`) |
| `tarefa.editada` | A task's fields changed | `tarefa`, `card` (or `null`), `campos` (the names of the fields that changed) |
| `tarefa.concluida` | A task was completed | `tarefa`, `card` (or `null`) |
| `tarefa.apagada` | A task was deleted | `tarefa` (as it was), `card` (or `null`) |

`card`, `tarefa` and `comentario` have the same fields as in the API's answers, and `fluxo` and the columns are `{"id", "nome"}`. A card created in a column sends `card.criado` and `card.movido`. Secret cards, private tasks and the tasks of secret cards are never sent. With a flow chosen, a task is sent only when its card is in that flow.

### The request

```json
{
  "id": "6f1d2c8e-3b0a-4f5e-9c47-2a8d1e0b7c35",
  "evento": "card.movido",
  "quando": "2026-12-25T20:04:11.512Z",
  "organizacao": {"slug": "exemplo", "nome": "Agência Maré"},
  "autor": {"id": 3, "nome": "Ana Souza"},
  "automacao": null,
  "dados": {
    "card": {"numero": 30, "titulo": "Proposta para a padaria", "status": "ativo", "...": "..."},
    "fluxo": {"id": 2, "nome": "Comercial"},
    "de_coluna": {"id": 5, "nome": "Novo contato"},
    "para_coluna": {"id": 6, "nome": "Reunião marcada"}
  }
}
```

`id` identifies the event, the same for every webhook that gets it. `autor` is `null` when no person made the change (a public form, the service inbox, an automation), and `automacao` holds the rule's name when an automation made it. A test delivery has `evento` `teste` and `dados` `{"webhook": "<its name>"}`.

| Header | Value |
|---|---|
| `Content-Type` | `application/json; charset=utf-8` |
| `User-Agent` | `Cardume-Webhooks/1` |
| `X-Cardume-Evento` | The event, as in the body |
| `X-Cardume-Entrega` | The delivery's id, the same in every attempt: use it to ignore a delivery that arrives twice |
| `X-Cardume-Assinatura` | `t=<Unix time>,v1=<signature>` |

Answer with any `2xx` status within 10 seconds, and do the slow work afterwards. Redirects are not followed: they count as failures.

### Checking the signature

`v1` is the HMAC-SHA256, in hexadecimal, of `t`, a dot and the body, with the webhook's secret as the key. Check it against the body exactly as it arrived, before parsing the JSON; compare in constant time; and refuse a `t` more than five minutes from your clock, so a delivery someone caught cannot be sent again later.

Python:

```python
import hashlib
import hmac
import time


def valid_signature(secret: str, header: str, body: bytes, tolerance: int = 300) -> bool:
    parts = dict(part.split("=", 1) for part in header.split(",") if "=" in part)
    moment, received = parts.get("t", ""), parts.get("v1", "")
    if not moment.isdigit() or abs(time.time() - int(moment)) > tolerance:
        return False
    expected = hmac.new(secret.encode(), f"{moment}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, received)
```

Node.js, with `body` as the raw bytes (for example, from `express.raw()`):

```js
const crypto = require("node:crypto");

function validSignature(secret, header, body, tolerance = 300) {
  const parts = Object.fromEntries(header.split(",").map((part) => part.split("=")));
  const moment = Number(parts.t);
  if (!Number.isInteger(moment) || Math.abs(Date.now() / 1000 - moment) > tolerance) return false;
  const expected = crypto.createHmac("sha256", secret).update(`${parts.t}.`).update(body).digest("hex");
  const received = String(parts.v1 ?? "");
  return received.length === expected.length && crypto.timingSafeEqual(Buffer.from(received), Buffer.from(expected));
}
```

On the webhook's page, **Make a new secret** replaces it at once: the other system refuses the deliveries until it gets the new one.

### Attempts and failures

The worker (`manage.py trabalhador`) sends each delivery within about half a minute. One that fails (no answer within 10 seconds, a status other than `2xx`, an address that cannot be reached) is tried again after 1 minute, 5 minutes, 30 minutes, 2 hours, 6 hours, 12 hours and 24 hours: 8 attempts in about two days. A delivery that is tried again arrives after later ones, so order them by `quando`.

After 5 deliveries in a row fail every attempt, the webhook turns itself off, with a notice on its page and a line in the audit log; turning it back on starts the count over. The webhook's page lists its last 30 deliveries with their status, the answer and the body, and a failed one can be sent again. Deliveries are kept for 30 days.

### Addresses Cardume refuses

Webhooks call only public addresses, over HTTPS. A name that resolves to a private, local or reserved address (`10.0.0.5`, `127.0.0.1`, `169.254.169.254`, `fd00::1`...) is refused when the webhook is saved and again when each delivery connects, and the delivery connects to the address that was checked, so a webhook cannot reach the server's own network. An installation that integrates with systems on its internal network can set `WEBHOOKS_REDE_INTERNA=True`, which allows those addresses, over HTTP too.
