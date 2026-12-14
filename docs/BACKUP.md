# Backup and restore

Everything Cardume keeps is in its PostgreSQL database: accounts, organizations, flows, cards, tasks, the audit log, and even the organizations' logos and the files people upload. A copy of the database is a copy of Cardume.

## What to keep

| What | Why | How often |
|---|---|---|
| The database | All the data | Every day, at least |
| `.env` | `SECRET_KEY` signs sessions and password reset links: without it, everyone has to sign in again. It also holds the database and email passwords. | Whenever it changes |
| Caddy's `caddy_dados` volume (Docker Compose with `--profile https`) | The HTTPS certificates. Caddy gets them again on its own, but Let's Encrypt limits how many it issues per week. | Optional |

The database copy holds people's personal data. Encrypt it, keep it away from the server (another machine, or object storage), and only for as long as you need: an account deleted in Cardume stays in the older copies until they expire, so say how long you keep them in your privacy policy.

## With Docker Compose

Run these in the folder with `compose.yaml`. The `-T` matters: without it Docker adds a terminal that corrupts the file.

**Back up:**

```bash
docker compose exec -T banco pg_dump -U cardume --format=custom cardume > cardume-$(date +%F).dump
```

**Restore** (it replaces everything in the database with the copy; the app and its worker stop meanwhile):

```bash
docker compose stop app trabalhador
docker compose exec -T banco pg_restore -U cardume -d cardume --clean --if-exists --no-owner < cardume-2026-12-09.dump
docker compose start app trabalhador
```

**Move to a new server:** clone the repository, bring the old `.env`, start only the database with `docker compose up -d banco`, restore as above (skipping `stop` and `start`), then start everything with `docker compose --profile https up -d --build`. Cardume applies any newer migrations on startup.

**Every day, keeping two weeks of copies**, in the server's crontab (`crontab -e`; `%` has to be written `\%` there):

```cron
0 3 * * * cd /srv/cardume && docker compose exec -T banco pg_dump -U cardume --format=custom cardume > backups/cardume-$(date +\%F).dump && find backups -name 'cardume-*.dump' -mtime +14 -delete
```

Then copy the `backups` folder elsewhere, encrypted: tools such as [restic](https://restic.net) or [rclone](https://rclone.org) with encryption do both.

## Without Docker

The same commands with the address from `DATABASE_URL`:

```bash
pg_dump --format=custom "$DATABASE_URL" > cardume-$(date +%F).dump
```

```bash
pg_restore --clean --if-exists --no-owner -d "$DATABASE_URL" cardume-2026-12-09.dump
```

Stop Cardume and its worker (`manage.py trabalhador`) before restoring, and start them after. Restore into the same PostgreSQL major version or a newer one; `pg_restore` must be at least as new as the `pg_dump` that made the file.

## Test the restore

A copy is only good if it comes back. Every few months, restore the latest one into a scratch database and look around:

```bash
createdb cardume_teste
pg_restore --no-owner -d cardume_teste cardume-2026-12-09.dump
DATABASE_URL=postgres:///cardume_teste python manage.py migrate --check
dropdb cardume_teste
```

The project's CI backs up and restores a running Docker Compose installation with the commands above on every change.
