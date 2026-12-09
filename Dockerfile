# Imagem de produção do Cardume: o gunicorn serve o Django e o whitenoise serve os arquivos estáticos.
FROM python:3.14-slim

# WEB_CONCURRENCY é o número de processos do gunicorn; ajuste no .env conforme os núcleos do servidor
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    WEB_CONCURRENCY=3

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# a chave e o banco desta linha só existem para o comando rodar; os de verdade vêm do .env
RUN SECRET_KEY=so-para-coletar-os-estaticos DATABASE_URL=postgres:///nenhum \
        python manage.py collectstatic --noinput \
    && useradd --system --no-create-home cardume

USER cardume
EXPOSE 8000

ENTRYPOINT ["sh", "deploy/iniciar.sh"]
# sem o socket de controle do gunicorn (o gunicornc): no contêiner quem reinicia e escala é o Docker,
# e o usuário cardume não tem pasta pessoal para criar o socket
CMD ["gunicorn", "config.wsgi", "--bind", "0.0.0.0:8000", "--worker-tmp-dir", "/dev/shm", "--no-control-socket", \
     "--access-logfile", "-"]
