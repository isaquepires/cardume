# Contributing

Thanks for your interest! Cardume is built for Brazilian teams, so its interface is written in Portuguese and translated to English, and contributors from anywhere are welcome: code, tests, documentation, translations, ideas and bug reports.

## Before you start

- Read [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). It explains the concepts, the decisions and the roadmap, and has a [glossary](docs/ARCHITECTURE.md#glossary) of the Portuguese names you will find in the code.
- For anything big (a new feature, a change to the data model), open an issue first so we can agree on the approach.

## Languages

- **English** for documentation, code comments, docstrings and commit messages, so anyone can follow along. The README is the exception: it also has a Portuguese version, `README.pt-BR.md`, which uses full addresses for its links and images because it is also the Home page of the repository's wiki. Change both together, and copy the Portuguese one to the wiki's `Home.md`.
- **Portuguese** for the domain and the interface: model, function and variable names, and the source of every text people see on screen. Use whole words, no abbreviations (`criar_card`, `entrou_na_coluna_em`). Well-known technical terms can stay in English (`WIP`, `lead time`).

## Translations

Every text on screen is written in Portuguese and marked for translation: `{% translate %}` or `{% blocktranslate %}` in templates, `gettext` (`_`) in views and services, `gettext_lazy` in models and forms. Texts with values use named placeholders (`_("Card %(numero)s salvo.") % {...}`), never f-strings, so translators can move the words around. Dates use the formats `MONTH_DAY_FORMAT`, `SHORT_DATE_FORMAT` and `SHORT_DATETIME_FORMAT`, not fixed patterns.

After adding or changing texts, update the catalog and compile it. This needs GNU gettext (`sudo apt install gettext` on Debian and Ubuntu):

```bash
.venv/bin/python manage.py makemessages -l en --no-wrap --no-location --ignore=docs --ignore=estaticos --ignore=.venv
.venv/bin/python manage.py compilemessages --ignore=.venv
```

Then fill in the new entries in `locale/en/LC_MESSAGES/django.po`, remove any `fuzzy` flag after checking the text, compile again and commit both `django.po` and `django.mo`. The tests fail while an entry is missing, fuzzy or not compiled, and CI fails if the catalog is out of date with the code. To add a language, add it to `LANGUAGES` in `config/settings.py`, run `makemessages -l <code>` and, if its date formats differ, add a module to `config/formatos/`.

## Conventions

- **State changes only through the services:** views, commands and automations call the functions in `servicos.py`, which validate, write the `Evento` and fire the signals. Never change a `Card`, `Vinculo` or `Tarefa` directly in a view.
- **Access is always scoped:** every organization view uses `@com_organizacao`, and every query starts from `visiveis_para(membro)`. Never fetch an object by the `id` from the URL alone.
- **Administrative changes leave a trail:** a service that changes people, profiles, settings or flows takes the author as `por=` and calls `organizacoes.auditoria.registrar`.
- **Personal data:** a new model that points to a person says what happens to it when the account is deleted (`SET_NULL` for work that belongs to the organization), and what it keeps about the person goes into the export in `contas/servicos.py`. See [Personal data](docs/ARCHITECTURE.md#personal-data).
- **Interface text:** short sentences, in the active voice, saying what happens ("Criar fluxo", not "Enviar"). Error messages say what went wrong and how to fix it.
- **Accessibility:** everything works from the keyboard, with labeled fields and a visible focus.
- **No needless dependencies:** before adding a library, check whether Django or a few lines of code will do. A new one goes in `requirements.in` as well as in `requirements.txt`: the automatic updates rebuild the second from the first, and drop what is missing there.

## Writing a module

A feature that not every team needs is a module (see [Modules](docs/ARCHITECTURE.md#modules)). In short:

1. Create a Django app and give its `AppConfig` a `modulo`:

   ```python
   from modulos import ItemDeMenu, Modulo, Permissao

   class HorasConfig(AppConfig):
       name = "horas"
       modulo = Modulo(
           codigo="horas",
           titulo=_("Horas"),
           descricao=_("Apontamento de horas nos cards."),
           menu=(ItemDeMenu(_("Horas"), "horas:inicio"),),
           paineis={"card": "horas/painel_do_card.html"},
           urls="horas.urls",
           permissoes=(Permissao("horas.registrar", _("Registrar horas nos cards")),),
       )
   ```

2. Its views use `@com_organizacao(modulo="horas", permissao="horas.registrar")`, and its URLs only need the part after `/o/<slug>/horas/`. Its permissions start with its code; members get them like the core's (by default the built-in member profile has them and the guest one does not), and elsewhere it checks `membro.pode("horas.registrar")`.
3. To react to the work, connect to the signals in `trabalho/sinais.py` in `ready()` and check `ligado(organizacao, "horas")` first.
4. Work that has to happen later or regularly goes in `periodicas=("horas.tarefas.fechar_o_mes",)`: the worker (`manage.py trabalhador`) calls those functions every 30 seconds. Keep what is due in a table of your own and pick it up with `select_for_update(skip_locked=True)`, as `automacoes/motor.py` does.
5. Actions on the organization's settings go to the audit log: declare them in `ready()` with `organizacoes.auditoria.registrar_acoes(...)` and write them with `auditoria.registrar(...)`.
6. Import the core, never another module, and change the core's data only through its services.
7. Add it to `MODULOS_EMBUTIDOS` in `config/settings.py` if it comes with Cardume, or publish it as a package with a `cardume.modulos` entry point (`horas = "horas"`) and list it in `MODULOS`. Its tests should skip themselves when it is not installed (see `automacoes/tests/__init__.py`), since the CI also runs with the core alone.

`modulos/tests/exemplo/` is a complete, minimal module used by the tests; `automacoes/` is a real one.

## Workflow

1. Create a branch from `main`.
2. Write tests along with the code (`<app>/tests/`). The minimum coverage is 95%.
3. Run `.venv/bin/ruff check .` and `.venv/bin/python manage.py test`.
4. If you changed models, generate the migration (`makemigrations`) and make sure it is in the commit.
5. Open the pull request explaining what changes and why.

By contributing, you agree to license your contribution under AGPL-3.0-or-later, the same license as the project.

## Releases

Versions follow [semantic versioning](https://semver.org); until 1.0, a minor version may change the settings or the API. To publish one: set `version` in `pyproject.toml` and in the examples of both READMEs, `docs/SERVER.md` and the problem form (`.github/ISSUE_TEMPLATE/problem.yml`), push to `main`, wait for a green CI and create the GitHub release on that commit, with a tag such as `v0.1.0` and notes saying what changed and what to do when updating.
