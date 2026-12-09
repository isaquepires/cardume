# Contributing

Thanks for your interest! Cardume is built for Brazilian teams, so its interface is in Portuguese, but contributors from anywhere are welcome: code, tests, documentation, translations, ideas and bug reports.

## Before you start

- Read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). It explains the concepts, the decisions and the roadmap, and has a [glossary](docs/ARCHITECTURE.md#glossary) of the Portuguese names you will find in the code.
- For anything big (a new feature, a change to the data model), open an issue first so we can agree on the approach.

## Languages

- **English** for documentation, code comments, docstrings and commit messages, so anyone can follow along.
- **Portuguese** for the domain and the interface: model, function and variable names, and every text people see on screen. Use whole words, no abbreviations (`criar_card`, `entrou_na_coluna_em`). Well-known technical terms can stay in English (`WIP`, `lead time`).

## Conventions

- **State changes only through the services:** views, commands and automations call the functions in `servicos.py`, which validate, write the `Evento` and fire the signals. Never change a `Card`, `Vinculo` or `Tarefa` directly in a view.
- **Access is always scoped:** every organization view uses `@com_organizacao`, and every query starts from `visiveis_para(membro)`. Never fetch an object by the `id` from the URL alone.
- **Interface text:** short sentences, in the active voice, saying what happens ("Criar fluxo", not "Enviar"). Error messages say what went wrong and how to fix it.
- **Accessibility:** everything works from the keyboard, with labeled fields and a visible focus.
- **No needless dependencies:** before adding a library, check whether Django or a few lines of code will do.

## Workflow

1. Create a branch from `main`.
2. Write tests along with the code (`<app>/tests/`). The minimum coverage is 95%.
3. Run `.venv/bin/ruff check .` and `.venv/bin/python manage.py test`.
4. If you changed models, generate the migration (`makemigrations`) and make sure it is in the commit.
5. Open the pull request explaining what changes and why.

By contributing, you agree to license your contribution under AGPL-3.0-or-later, the same license as the project.
