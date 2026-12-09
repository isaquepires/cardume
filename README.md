<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/imagens/logo-escuro.svg">
    <img src="docs/imagens/logo.svg" alt="Cardume" width="290">
  </picture>
</p>

## vibe coded -- just like fishes in the river flow

<p align="center">Gestão do trabalho da equipe em <strong>fluxos</strong>, de código aberto e auto-hospedável.</p>

![Quadro do fluxo Comercial: cada coluna é uma etapa, e a coluna Proposta enviada está amarela porque tem 4 cards para um limite de 3](docs/imagens/quadro.png)

No Cardume, cada projeto, cliente, chamado ou pedido é um **card**, e o mesmo card pode estar em **vários fluxos ao mesmo tempo**: o projeto de um cliente anda no fluxo comercial, no de produção e no financeiro, cada um na sua etapa, sem cópias. Tudo o que acontece com o card fica na linha do tempo dele.

> Estado: **fase 1 (núcleo)**. Já dá para usar com uma equipe pequena. Automações, contatos, formulários, indicadores e API vêm nas próximas fases (veja o [plano](docs/ARQUITETURA.md#plano-por-fases)).

## O que já faz

- **Organizações** com pessoas em três papéis: administrador, membro e convidado.
- **Fluxos** em quadro kanban, públicos ou privados, com colunas de entrada, andamento e finalizados, **limite de WIP** (a raia enche como um nível de água e fica amarela quando passa do limite) e **tempo previsto** por coluna (o card ganha um aviso quando passa do tempo).
- **Cards** com número sequencial, descrição, líder, equipe, tags, prazo, status (ativo, finalizado, cancelado), card pai e filhos, e a opção de card secreto.
- **Um card em vários fluxos**, movido em cada um de forma independente.
- **Arrastar e soltar** no quadro, e também pelo teclado (Alt + setas), com filtros por texto, tag e liderança.
- **Tarefas** com responsável, prazo e prioridade, dentro de um card ou soltas, e a página "Minhas tarefas" (atrasadas, hoje, próximas).
- **Linha do tempo** do card com comentários e o registro automático de cada mudança: criação, movimentação, vínculos, status, edição e tarefas.
- **Painel** pessoal e **busca** de cards por texto ou número.

## Telas

As telas abaixo usam os dados inventados do comando `criar_exemplo`.

**O mesmo card em outro fluxo.** O fluxo Produção tem alguns dos mesmos cards do Comercial, cada um na sua etapa. O card #3 está amarelo porque passou do tempo previsto na coluna Revisão do cliente.

![Quadro do fluxo Produção com quatro colunas, do Briefing ao Entregue, e um card com tempo estourado](docs/imagens/producao.png)

**A página do card.** Tarefas, linha do tempo com comentários e cada mudança registrada, e ao lado o status, as pessoas, os fluxos em que o card está e os cards filhos.

![Página do card #1, com tarefas, linha do tempo e os dois fluxos em que ele está](docs/imagens/card.png)

**O painel.** As tarefas abertas da pessoa, os cards em que ela está e os fluxos da organização.

![Painel com as tarefas abertas, os cards da pessoa e os fluxos](docs/imagens/painel.png)

**No celular.** As raias rolam para o lado e o menu quebra em linhas.

<img src="docs/imagens/celular.png" alt="Quadro do fluxo Comercial numa tela de celular" width="320">

## Como rodar

Precisa de Python 3.14 e PostgreSQL.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env    # preencha SECRET_KEY, ponha DEBUG=True e ajuste o DATABASE_URL
createdb cardume
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
```

Abra http://localhost:8000, crie sua conta e a sua organização.

Para conhecer o sistema com dados inventados (uma agência com dois fluxos, cards, tarefas e quatro pessoas), rode `.venv/bin/python manage.py criar_exemplo` e entre em `/o/exemplo/`. O comando só funciona com `DEBUG=True` e diz qual conta usar.

### Com Docker Compose

O jeito mais curto de pôr o Cardume num servidor. O `compose.yaml` sobe o PostgreSQL, o Cardume (que aplica as migrações ao iniciar) e, com `--profile https`, o [Caddy](https://caddyserver.com), que pede e renova sozinho o certificado HTTPS.

```bash
git clone https://github.com/isaquepires/cardume.git
cd cardume
cp .env.example .env
```

No `.env`:

- `SECRET_KEY` e `SENHA_DO_BANCO`: gere cada uma com `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`.
- `ALLOWED_HOSTS` e `DOMINIO`: o seu domínio, que já precisa apontar para o servidor, com as portas 80 e 443 abertas.
- `ACESSO_POR_HTTPS=True` e `PROXY_COM_HTTPS=True`.
- O e-mail por SMTP, como na lista abaixo.

Depois:

```bash
docker compose --profile https up -d --build
```

Sem o `--profile https`, o Cardume fica só em http://127.0.0.1:8000, para quem já tem um proxy na frente. No dia a dia:

| Para | Rode |
|---|---|
| Atualizar para a versão nova | `git pull && docker compose --profile https up -d --build` |
| Ver os registros | `docker compose logs -f app` |
| Copiar o banco | `docker compose exec banco pg_dump -U cardume cardume > cardume.sql` |

Os dados do banco ficam no volume `cardume_banco`, que sobrevive a atualizações e a `docker compose down` (mas não a `down --volumes`).

### Produção sem Docker

- `DEBUG=False`, uma `SECRET_KEY` longa, `ALLOWED_HOSTS` com o seu domínio e `ACESSO_POR_HTTPS=True` (mais `PROXY_COM_HTTPS=True` e `CSRF_TRUSTED_ORIGINS` se houver um proxy TLS na frente).
- E-mail por SMTP (`EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` e as variáveis `EMAIL_*`), para cadastro e recuperação de senha.
- `python manage.py collectstatic` antes de subir, e o servidor com `gunicorn config.wsgi`.
- Confira tudo com `python manage.py check --deploy --fail-level WARNING`.

## Testes

```bash
.venv/bin/python manage.py test
.venv/bin/ruff check .
```

Os testes criam e apagam um banco próprio, então o usuário do banco precisa poder criar bancos. A cada pull request, o GitHub Actions roda as verificações de dependências (`pip check`, `pip-audit`), o `ruff`, as migrações, a verificação de implantação e os testes com cobertura mínima de 95%, num PostgreSQL de verdade. Também sobe o `compose.yaml` como num servidor e confere se o Cardume responde.

## Arquitetura

Um monolito Django modular, com PostgreSQL, telas do servidor com HTMX e um JavaScript pequeno e próprio para o quadro. Toda mudança de estado passa pelos serviços (`trabalho/servicos.py`), que gravam a linha do tempo e disparam sinais de domínio; as automações, os webhooks e os indicadores das próximas fases vão escutar esses sinais.

| Pasta | O que tem |
|---|---|
| `contas/` | O usuário, com login por e-mail (django-allauth) |
| `organizacoes/` | Organizações, membros, papéis e o controle de acesso (`acesso.py`) |
| `trabalho/` | Fluxos, colunas, cards, vínculos, tarefas, tags e a linha do tempo |
| `deploy/` | O início do contêiner e o Caddyfile, usados pelo `Dockerfile` e pelo `compose.yaml` |
| `docs/ARQUITETURA.md` | Conceitos, decisões e o plano por fases |

## Contribuir

Veja o [CONTRIBUTING.md](CONTRIBUTING.md). Ideias e erros podem ir para as issues do repositório.

## Licença

[GNU Affero General Public License v3.0](LICENSE) ou posterior. Você pode usar, estudar, alterar e redistribuir o Cardume; se oferecer uma versão alterada como serviço pela rede, precisa disponibilizar o código-fonte dela aos usuários.
