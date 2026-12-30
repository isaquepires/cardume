"""Cardume's settings.

Everything that changes between installations comes from environment variables (or from the .env file in
development); the names are listed in .env.example.
"""

from pathlib import Path

import dj_database_url
from decouple import Csv, config

from modulos.instalacao import apps_dos_modulos

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config("SECRET_KEY")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())
# Own domains per organization (see docs/ARCHITECTURE.md, "Brand and white-label"): Django then accepts any host, and
# organizacoes.dominios.DominioDaOrganizacao checks each one against the installation's hosts and the organizations'
DOMINIOS_PROPRIOS = config("DOMINIOS_PROPRIOS", default=False, cast=bool)
HOSTS_DA_INSTALACAO = ALLOWED_HOSTS
if DOMINIOS_PROPRIOS:
    ALLOWED_HOSTS = ["*"]
CSRF_TRUSTED_ORIGINS = config("CSRF_TRUSTED_ORIGINS", default="", cast=Csv())
# The site's address, for the links in what is sent with nobody's request at hand (emails from the worker)
ENDERECO_DO_SITE = config("ENDERECO_DO_SITE", default="http://localhost:8000").rstrip("/")
# The service inbox (the atendimento module): one mailbox of the installation, which the worker reads over IMAP. Each
# organization's address is this one with a key after a "+", so the mailbox must take plus addressing
CAIXA_ENDERECO = config("CAIXA_ENDERECO", default="").strip().lower()
# Webhooks (the webhooks module) reach only public addresses over HTTPS; True lets them call addresses of the internal
# network too, over HTTP as well, for an installation that integrates with its own systems
WEBHOOKS_REDE_INTERNA = config("WEBHOOKS_REDE_INTERNA", default=False, cast=bool)
# The same for the companies' sign-in providers (the sso module), for one that only exists on the internal network
SSO_REDE_INTERNA = config("SSO_REDE_INTERNA", default=False, cast=bool)
# How often, in seconds, an open board or card asks whether it changed (the aovivo module), from 2 up
AOVIVO_SEGUNDOS = config("AOVIVO_SEGUNDOS", default=5, cast=int)
# WhatsApp (the whatsapp module): Meta's API and its version. Another address is for tests; a plain HTTP one can only be
# a server of the installation's own, so then the internal network may be reached
WHATSAPP_API = config("WHATSAPP_API", default="https://graph.facebook.com/v27.0").rstrip("/")
WHATSAPP_REDE_INTERNA = WHATSAPP_API.startswith("http://")
CAIXA_IMAP_SERVIDOR = config("CAIXA_IMAP_SERVIDOR", default="")
CAIXA_IMAP_PORTA = config("CAIXA_IMAP_PORTA", default=993, cast=int)
CAIXA_IMAP_USUARIO = config("CAIXA_IMAP_USUARIO", default="")
CAIXA_IMAP_SENHA = config("CAIXA_IMAP_SENHA", default="")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_htmx",
    "allauth",
    "allauth.account",
    "contas",
    "modulos",
    "organizacoes",
    "trabalho",
]

# Modules (see docs/ARCHITECTURE.md, "Modules"): the ones that come with Cardume are listed here, and the MODULOS
# variable replaces the list (app paths, or names from the "cardume.modulos" entry point group of installed packages)
# (empty or unset: the built-in ones; "nenhum": the core alone)
MODULOS_EMBUTIDOS = ["agenda", "aovivo", "api", "aplicativo", "arquivos", "atendimento", "automacoes", "campos", "contatos", "cronograma", "diretorio", "formularios", "horas", "importacao", "indicadores", "modelos", "notificacoes", "portal", "recorrencia", "relatorios", "sinalizacao", "sso", "versoes", "webhooks", "whatsapp"]
_modulos = config("MODULOS", default="").strip() or ",".join(MODULOS_EMBUTIDOS)
APPS_DOS_MODULOS = apps_dos_modulos([] if _modulos == "nenhum" else Csv()(_modulos))
INSTALLED_APPS += APPS_DOS_MODULOS

MIDDLEWARE = [
    "organizacoes.dominios.DominioDaOrganizacao",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    # picks the language from the language cookie, then from the browser's Accept-Language header
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "contas.middleware.LembrarIdioma",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "organizacoes.context_processors.organizacao",
                "organizacoes.context_processors.marca",
                "modulos.context_processors.modulos",
                "trabalho.context_processors.menu",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# DATABASE_URL, for example postgres://user:password@localhost:5432/cardume
# (or postgres:///cardume for the system user through the local socket)
DATABASES = {
    "default": dj_database_url.parse(config("DATABASE_URL"), conn_max_age=60, conn_health_checks=True),
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "contas.Usuario"
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Sign-in with email and password (django-allauth handles sign-up, password reset and verification)
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "inicio"
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_SIGNUP_FORM_CLASS = "contas.forms.CadastroForm"
ACCOUNT_ADAPTER = "contas.adaptador.Adaptador"
# False: only people invited to an organization create an account, for an installation open to the internet but not to
# everyone
CADASTRO_ABERTO = config("CADASTRO_ABERTO", default=True, cast=bool)
ACCOUNT_EMAIL_VERIFICATION = config("VERIFICACAO_DE_EMAIL", default="optional")
ACCOUNT_LOGOUT_ON_PASSWORD_CHANGE = False
ACCOUNT_SESSION_REMEMBER = None

# Email: without EMAIL_BACKEND, emails are printed to the terminal; with SMTP, the options come from the EMAIL_* variables
_ENVIO_DE_EMAIL = config("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
_OPCOES_DE_EMAIL = {}
if _ENVIO_DE_EMAIL.endswith("smtp.EmailBackend"):
    _OPCOES_DE_EMAIL = {
        "host": config("EMAIL_HOST", default="localhost"),
        "port": config("EMAIL_PORT", default=587, cast=int),
        "username": config("EMAIL_HOST_USER", default=""),
        "password": config("EMAIL_HOST_PASSWORD", default=""),
        "use_tls": config("EMAIL_USE_TLS", default=True, cast=bool),
        "timeout": 20,
    }
MAILERS = {"default": {"BACKEND": _ENVIO_DE_EMAIL, "OPTIONS": _OPCOES_DE_EMAIL}}
# White-label (see docs/ARCHITECTURE.md, "Brand and white-label"): the product's name, main color and logo for the
# whole installation; each organization can set its own color and logo
MARCA_NOME = config("MARCA_NOME", default="Cardume")
MARCA_COR = config("MARCA_COR", default="")
MARCA_LOGO = config("MARCA_LOGO", default="")
# The AGPL requires offering the source code to everyone who uses the system over the network, whatever the brand:
# whoever changes the code points this to their own repository
CODIGO_FONTE = config("CODIGO_FONTE", default="https://github.com/isaquepires/cardume")

DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default=f"{MARCA_NOME} <nao-responda@localhost>")

# Interface texts are written in Brazilian Portuguese and translated through locale/; pt-br is the fallback
LANGUAGE_CODE = "pt-br"
LANGUAGES = [("pt-br", "Português"), ("en", "English")]
LOCALE_PATHS = [BASE_DIR / "locale"]
# date formats that differ from Django's defaults for each language (see config/formatos/)
FORMAT_MODULE_PATH = ["config.formatos"]
TIME_ZONE = config("TIME_ZONE", default="America/Sao_Paulo")
USE_I18N = True
USE_TZ = True

# Files (the arquivos module): they live in the database, so the database copy keeps being a copy of Cardume
ARQUIVOS_COTA_MB = config("ARQUIVOS_COTA_MB", default=1024, cast=int)
ARQUIVOS_TAMANHO_MAXIMO_MB = config("ARQUIVOS_TAMANHO_MAXIMO_MB", default=20, cast=int)

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "estaticos"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # outside development, static files get a hash in their names (long caching) and are compressed;
    # this needs collectstatic before starting the server or running the tests
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if DEBUG
        else "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

# Production: set ACESSO_POR_HTTPS=True (and PROXY_COM_HTTPS=True when a TLS proxy sits in front)
if config("PROXY_COM_HTTPS", default=False, cast=bool):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
if config("ACESSO_POR_HTTPS", default=False, cast=bool):
    SECURE_SSL_REDIRECT = True
    # Caddy asks over plain HTTP, inside Docker's network, whether a domain may get a certificate
    SECURE_REDIRECT_EXEMPT = [r"^dominios/permitido/$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_AGE = config("SESSAO_MINUTOS", default=60 * 24 * 14, cast=int) * 60
