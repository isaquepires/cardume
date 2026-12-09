#!/bin/sh
# Ponto de entrada do contêiner: aplica as migrações pendentes e entrega o processo ao comando (o gunicorn, por padrão).
set -e
python manage.py migrate --noinput
exec "$@"
