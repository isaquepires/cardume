# Security policy

## Reporting a vulnerability

Please report security problems privately, through GitHub's [Report a vulnerability](https://github.com/isaquepires/cardume/security/advisories/new) form, and not in a public issue, discussion or pull request.

Tell us:

- the version or commit you looked at;
- the steps to reproduce it, with the requests or a short script if you have them;
- what an attacker gains: whose data they can read or change, and what access they need first;
- whether it is already public, or known to anyone else.

What happens next:

- We confirm we got the report within 7 days.
- For a confirmed problem, we say how and when we plan to fix it within 30 days, and keep you posted until it ships.
- The fix comes with a GitHub security advisory that credits you, unless you would rather not be named.
- Please keep the details private until the fix is out, or for 90 days after your report, whichever comes first. If the fix needs longer, we will talk about it with you.

## Supported versions

Fixes go to the `main` branch and into a new [release](https://github.com/isaquepires/cardume/releases); older releases do not get them. Run the latest release or the latest `main`, and update often (see "Day to day" in the [README](README.md#with-docker-compose)).

## Scope

In scope: the code in this repository and its default deployment (`Dockerfile`, `compose.yaml`, `deploy/`). Problems that matter most here:

- a person seeing or changing data of an organization they are not in;
- a member doing what their access profile does not allow, or seeing a private flow, a secret card or a private task they should not see;
- taking over another person's account or session;
- running code on the server, or reading its secrets.

Out of scope:

- installations run by other people: report those to whoever runs them;
- attacks that need an admin account of the installation (`/admin/`), or access to the server;
- missing headers or settings without a way to exploit them;
- denial of service by sheer volume, and social engineering.

## Running Cardume safely

If you run an installation, you are responsible for its security and for the personal data in it. At least:

- `DEBUG=False`, a long random `SECRET_KEY` and database password, kept out of version control.
- HTTPS (`ACESSO_POR_HTTPS=True`), and `python manage.py check --deploy --fail-level WARNING` with no warnings.
- `CADASTRO_ABERTO=False`, unless anyone on the internet should be able to create an account and an organization.
- Update often, and watch this repository's security advisories (Watch → Custom → Security alerts on GitHub).
- Give `/admin/` access (staff accounts) only to the people who run the installation, with strong passwords.
- Back up the database, encrypted and away from the server, and test the restore: see [docs/BACKUP.md](docs/BACKUP.md).
- Turn on `DOMINIOS_PROPRIOS` only if organizations use their own domains.

How Cardume protects data is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), under "Organizations and access" and "Personal data".
