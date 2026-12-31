# A server from scratch

From an empty server to Cardume on the internet, over HTTPS, with its emails going out and only the people you invite. It uses Docker Compose (`compose.yaml`), and the same steps serve a trial and an installation for good. The variables are described in the [README](../README.md#with-docker-compose) and in `.env.example`.

## 1. What you need

- **A server** you can reach over SSH, with a public address, 2 GB of memory and 20 GB of disk. The commands below are for Ubuntu 24.04 or later. Before choosing where, check that it lets email out: some providers block the SMTP ports (25, 465 and 587) on new servers. Many email services also take port 2525, which gets around that.
- **A domain**, with a subdomain only for Cardume, such as `cardume.example.com`. Browsers remember for a year that this address and everything under it answer only over HTTPS, so don't use the domain's root if other sites live under it.
- **An account that sends email** over SMTP: a mailbox with an app password, or an email delivery service. Invitations, new passwords, notifications and the client portal depend on it.

## 2. Point the address at the server

At whoever runs your domain's DNS, create an `A` record for the subdomain with the server's IPv4 address (and an `AAAA` with its IPv6 address, only if it has one). Check it from your computer, and go on when it answers with the server's address:

```bash
dig +short cardume.example.com
```

## 3. Get the server ready

Docker comes from Ubuntu itself, so it is updated along with the system:

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y docker.io docker-compose-v2 git
```

Let in only SSH and the web. If the provider has a firewall of its own, open the same ports there: 80 and 443 (TCP), and 443 (UDP) for HTTP/3.

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443
sudo ufw enable
```

Port 80 has to be open too: Let's Encrypt uses it to check that the domain is yours. The database and Cardume itself are not published.

## 4. Cardume and its settings

```bash
sudo git clone https://github.com/isaquepires/cardume.git /srv/cardume
cd /srv/cardume
sudo sh deploy/preparar.sh cardume.example.com
```

This follows `main`. To stay on a fixed version, pick one from the [releases](https://github.com/isaquepires/cardume/releases) and run `sudo git checkout v0.5.0` (with its name) before `preparar.sh`.

`deploy/preparar.sh` writes `.env` with the address, HTTPS, random keys and **sign-up by invitation only** (`CADASTRO_ABERTO=False`). Without that, anyone who finds the address can create an account.

Then open it with `sudo nano .env` and fill in the email:

| Variable | Value |
|---|---|
| `EMAIL_BACKEND` | `django.core.mail.backends.smtp.EmailBackend` |
| `EMAIL_HOST`, `EMAIL_PORT` | the service's server; port 587 with `EMAIL_USE_TLS=True` |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | the account and its app password, typed only here |
| `DEFAULT_FROM_EMAIL` | an address the account may send as, such as `Cardume <cardume@example.com>` |

If your provider asks for SPF, DKIM or DMARC records in the DNS, create them: without them many emails end up in spam.

## 5. Start

```bash
sudo docker compose --profile https up -d --build --wait
```

The first time takes a few minutes. Caddy gets the certificate on its own, and `https://` with your address shows the sign-in page. If the certificate does not come, `sudo docker compose logs caddy` says why; it is almost always the DNS or a closed port.

Check that emails leave:

```bash
sudo docker compose exec app python manage.py sendtestemail you@example.com
```

## 6. The first account

With sign-up closed, the first account is made on the server. It asks for the email and the password:

```bash
sudo docker compose exec app python manage.py createsuperuser
```

Sign in with it at your address and create your organization. From then on, bring people in under **People**: each one gets an email with a link to create their account. This account also opens `/admin/`, where the installation's plans and own domains are.

## 7. Before real data goes in

- Schedule the daily backup and copy it off the server: [BACKUP.md](BACKUP.md).
- Go through "Running Cardume safely" in [SECURITY.md](../SECURITY.md).
- Update often, with a backup first: `cd /srv/cardume && sudo git pull && sudo docker compose --profile https up -d --build --wait`. On a release, use `sudo git fetch --tags && sudo git checkout v0.5.0`, with the new version's name, instead of `git pull`. Going back to an older version means restoring the backup, because the migrations have already changed the database.

## What to try

Some parts only show how they do with real services, which the project's own tests replace with stand-ins:

- **The app on a phone:** open the address on an Android phone (Chrome) and an iPhone (Safari), sign in and follow **Install the app**, in the account menu. Check the name and the icon, and what shows with the phone in airplane mode.
- **Live updates:** the same board open on the phone and on the computer; move a card on one and watch the other.
- **The client portal:** turn it on, publish a card to a contact with an email address of yours and come in through the link. Check that it does not land in spam.
- **Notifications:** have someone else comment on a card of yours; the bell shows it when you load a page, or within a minute, and the email comes about two minutes later if you have not opened it by then.
- **Company sign-in and directory:** [SSO.md](SSO.md) and [SCIM.md](SCIM.md), first with a test account.
- **WhatsApp:** [WHATSAPP.md](WHATSAPP.md), with Meta's free test number.

If something does not match, please [open an issue](https://github.com/isaquepires/cardume/issues).

## Taking a trial down

This deletes the installation and **everything in it**, the database included:

```bash
cd /srv/cardume && sudo docker compose --profile https down --volumes
```

Then remove the DNS record, so the address does not point at a server that is no longer yours.
