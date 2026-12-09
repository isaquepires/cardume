# Cardume's production image: gunicorn serves Django and whitenoise serves the static files.
FROM python:3.14-slim

# WEB_CONCURRENCY is the number of gunicorn workers; adjust it in .env to the server's cores
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    WEB_CONCURRENCY=3

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# the key and database on this line only let the command run; the real ones come from .env
RUN SECRET_KEY=only-for-collectstatic DATABASE_URL=postgres:///none \
        python manage.py collectstatic --noinput \
    && useradd --system --no-create-home cardume

USER cardume
EXPOSE 8000

ENTRYPOINT ["sh", "deploy/iniciar.sh"]
# no gunicorn control socket (gunicornc): in a container, Docker restarts and scales the app,
# and the cardume user has no home directory to create the socket in
CMD ["gunicorn", "config.wsgi", "--bind", "0.0.0.0:8000", "--worker-tmp-dir", "/dev/shm", "--no-control-socket", \
     "--access-logfile", "-"]
