#!/bin/sh
# Container entrypoint: applies pending migrations, then hands the process over to the command (gunicorn by default).
set -e
python manage.py migrate --noinput
exec "$@"
