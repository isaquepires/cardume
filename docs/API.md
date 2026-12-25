# REST API

Cardume has a REST API so other systems (a spreadsheet, an ERP, a script, a BI tool) can read and change the work of an organization: its flows, cards, comments and tasks. It speaks JSON, and its changes go through the same services as the pages, so they write the same lines in the card's timeline, notify the same people and set off the same automations.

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
| `GET /fluxos/` | The flows the person sees, with their columns; `?arquivados=1` includes archived ones | |
| `GET /fluxos/{id}/` | One flow | |
| `GET /cards/` | The cards the person sees, most recently changed first | |
| `POST /cards/` | Creates a card | `cards.criar`; `cards.editar` for fields other than the title and description |
| `GET /cards/{numero}/` | One card, by its number | |
| `PATCH /cards/{numero}/` | Changes the fields sent | `cards.editar` |
| `POST /cards/{numero}/mover/` | Moves the card in one of its flows | `cards.editar` |
| `GET /cards/{numero}/comentarios/` | The card's comments, oldest first | |
| `POST /cards/{numero}/comentarios/` | Comments on the card | `cards.comentar` |
| `GET /cards/{numero}/tarefas/` | The card's tasks the person sees, open ones first | |
| `POST /cards/{numero}/tarefas/` | Creates a task on the card | `tarefas.gerenciar` |
| `GET /tarefas/` | The tasks the person sees | |
| `GET /tarefas/{id}/` | One task | |
| `PATCH /tarefas/{id}/` | Completes or reopens it | being its assignee, or `tarefas.gerenciar` |
| `GET /tags/` | The organization's tags | |
| `GET /pessoas/` | The organization's people | |

Every write also needs a key that is not read-only.

### Flows

A flow has `id`, `nome`, `descricao`, `privado`, `arquivado`, `criado_em`, `url` (its board) and `colunas`, in order, each with `id`, `nome`, `tipo` (`entrada`, `andamento` or `finalizado`), `ordem`, `limite_wip` and `tempo_estimado_horas` (`null` when not set).

### Cards

A card has:

| Field | |
|---|---|
| `numero` | Its number in the organization, as on the pages; the addresses use it |
| `titulo`, `descricao` | Title and description |
| `status` | `ativo`, `finalizado` or `cancelado` |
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
| `status` | `ativo`, `finalizado` or `cancelado` |
| `tag` | A tag's id |
| `lider` | A person's id, `eu` (the key's person) or `nenhum` |
| `atualizados_desde` | Changed since this moment (ISO 8601; encode `+` as `%2B`) |
| `busca` | Text in the title, or a number, such as `#42` (`%2342`) |

`POST /cards/` takes `titulo` (required), `descricao`, `coluna` (the card goes in at the end of it; without it, the card is in no flow), `card_pai` (a card's number), `prazo`, `lider`, `equipe`, `tags` and `secreto`. `PATCH` takes those same fields but `coluna` and `card_pai`, plus `status`; the fields not sent stay as they are, and `equipe` and `tags` replace the whole list. `secreto` and `card_pai` answer `recurso_desligado` when the organization turned that feature off.

`POST /cards/{numero}/mover/` takes `coluna`, which must be in a flow the card is in, and optionally `antes_de`, the number of a card in that column to place it before; without it, the card goes to the end. To put a card in another flow, use the card's page.

### Comments

A comment has `id`, `autor`, `texto` and `quando`. To comment, send `{"texto": "..."}`.

### Tasks

A task has `id`, `titulo`, `descricao`, `card` (its number, or `null`), `grupo` (`{"id", "nome"}` or `null`), `responsavel`, `prazo`, `prioridade` (1 low, 2 normal, 3 high, 4 urgent), `privada`, `concluida`, `concluida_em`, `concluida_por`, `criada_por` and `criada_em`.

`GET /tarefas/` filters: `responsavel` (an id, `eu` or `nenhum`), `concluidas` (`0` open, `1` completed) and `card` (a number). `POST /cards/{numero}/tarefas/` takes `titulo` (required), `descricao`, `responsavel`, `prazo`, `prioridade` (2 by default), `privada` and `grupo` (a group of that card). `PATCH /tarefas/{id}/` takes `{"concluida": true}` or `false`.

### People

Each person has `id`, `nome` and `papel` (`admin`, `membro`, `convidado` or `perfil`, a custom profile); admins also get `email`.
