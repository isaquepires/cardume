#!/bin/sh
# Writes the .env of a new server: the domain, HTTPS, random keys and sign-up by invitation only.
# Usage, in the folder with compose.yaml: sh deploy/preparar.sh cardume.example.com
set -eu
cd "$(dirname "$0")/.."

dominio=${1:-}
case $dominio in
  "" | -* | .* | *. | *..* | *[!a-z0-9.-]*)
    echo "Usage: sh deploy/preparar.sh cardume.example.com (the address alone, in lower case, without https://)" >&2
    exit 2 ;;
  *.*) ;;
  *) echo "The address needs a domain, such as cardume.example.com" >&2; exit 2 ;;
esac
# the keys in an existing .env open its database and sign its sessions: never written over
if [ -e .env ]; then
  echo "There is already an .env here. Edit it, or move it away to start over." >&2
  exit 1
fi

chave() { LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "$1"; }

umask 077 # the file holds passwords: only its owner reads it
sed \
  -e "s|^SECRET_KEY=.*|SECRET_KEY=$(chave 64)|" \
  -e "s|^SENHA_DO_BANCO=.*|SENHA_DO_BANCO=$(chave 40)|" \
  -e "s|^ALLOWED_HOSTS=.*|ALLOWED_HOSTS=$dominio|" \
  -e "s|^DOMINIO=.*|DOMINIO=$dominio|" \
  -e "s|^ENDERECO_DO_SITE=.*|ENDERECO_DO_SITE=https://$dominio|" \
  -e "s|^DEFAULT_FROM_EMAIL=.*|DEFAULT_FROM_EMAIL=Cardume <nao-responda@$dominio>|" \
  -e "s|^ACESSO_POR_HTTPS=.*|ACESSO_POR_HTTPS=True|" \
  -e "s|^PROXY_COM_HTTPS=.*|PROXY_COM_HTTPS=True|" \
  -e "s|^CADASTRO_ABERTO=.*|CADASTRO_ABERTO=False|" \
  .env.example > .env.novo
mv .env.novo .env

echo "Wrote .env for https://$dominio, with new keys and sign-up by invitation only."
echo "Next: fill in the EMAIL_* lines in it, then run: docker compose --profile https up -d --build"
