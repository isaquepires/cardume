# Cardume

Gestão do trabalho da equipe em **fluxos**, de código aberto e auto-hospedável.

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

### Produção

- `DEBUG=False`, uma `SECRET_KEY` longa, `ALLOWED_HOSTS` com o seu domínio e `ACESSO_POR_HTTPS=True` (mais `PROXY_COM_HTTPS=True` e `CSRF_TRUSTED_ORIGINS` se houver um proxy TLS na frente).
- E-mail por SMTP (`EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` e as variáveis `EMAIL_*`), para cadastro e recuperação de senha.
- `python manage.py collectstatic` antes de subir, e o servidor com `gunicorn config.wsgi`.
- Confira tudo com `python manage.py check --deploy --fail-level WARNING`.

## Testes

```bash
.venv/bin/python manage.py test
.venv/bin/ruff check .
```

Os testes criam e apagam um banco próprio, então o usuário do banco precisa poder criar bancos. A cada pull request, o GitHub Actions roda as verificações de dependências (`pip check`, `pip-audit`), o `ruff`, as migrações, a verificação de implantação e os testes com cobertura mínima de 95%, num PostgreSQL de verdade.

## Arquitetura

Um monolito Django modular, com PostgreSQL, telas do servidor com HTMX e um JavaScript pequeno e próprio para o quadro. Toda mudança de estado passa pelos serviços (`trabalho/servicos.py`), que gravam a linha do tempo e disparam sinais de domínio; as automações, os webhooks e os indicadores das próximas fases vão escutar esses sinais.

| Pasta | O que tem |
|---|---|
| `contas/` | O usuário, com login por e-mail (django-allauth) |
| `organizacoes/` | Organizações, membros, papéis e o controle de acesso (`acesso.py`) |
| `trabalho/` | Fluxos, colunas, cards, vínculos, tarefas, tags e a linha do tempo |
| `docs/ARQUITETURA.md` | Conceitos, decisões e o plano por fases |

## Contribuir

Veja o [CONTRIBUTING.md](CONTRIBUTING.md). Ideias e erros podem ir para as issues do repositório.

## Licença

[GNU Affero General Public License v3.0](LICENSE) ou posterior. Você pode usar, estudar, alterar e redistribuir o Cardume; se oferecer uma versão alterada como serviço pela rede, precisa disponibilizar o código-fonte dela aos usuários.
