"""Réglages communs. Les secrets viennent de l'environnement ou du fichier .env à la racine."""
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent  # backend/
REPO_DIR = BASE_DIR.parent

env = environ.Env()
# Les variables déjà présentes dans l'environnement gardent la priorité sur .env.
if (REPO_DIR / ".env").exists():
    environ.Env.read_env(REPO_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY", default="dev-insecure-change-me")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "orchestrator",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "harness.urls"
WSGI_APPLICATION = "harness.wsgi.application"
ASGI_APPLICATION = "harness.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
}

# --- Celery -------------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = None
CELERY_TASK_DEFAULT_QUEUE = "celery"
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = env.int("CELERY_TASK_TIME_LIMIT", default=1800)

# --- Orchestrateur ------------------------------------------------------
ROUTING_FILE = env("ROUTING_FILE", default=str(BASE_DIR / "routing.yaml"))
ARTIFACTS_DIR = env("ARTIFACTS_DIR", default=str(BASE_DIR / "artifacts"))

OLLAMA_URL = env("OLLAMA_URL", default="http://localhost:11434/v1")
OPENROUTER_URL = env("OPENROUTER_URL", default="https://openrouter.ai/api/v1")
OPENROUTER_API_KEY = env("OPENROUTER_API_KEY", default="")
# ANTHROPIC_API_KEY est lu directement par le SDK anthropic.

LLM_TIMEOUT = env.float("LLM_TIMEOUT", default=600.0)  # secondes par appel
CLAUDE_MAX_TOKENS = env.int("CLAUDE_MAX_TOKENS", default=16000)
CLAUDE_PLAN_EFFORT = env("CLAUDE_PLAN_EFFORT", default="high")
CLAUDE_REVIEW_EFFORT = env("CLAUDE_REVIEW_EFFORT", default="medium")
# Repli serveur d'Anthropic en cas de refus ("default" ou vide pour désactiver).
CLAUDE_FALLBACKS = env("CLAUDE_FALLBACKS", default="default")
MAX_REDO = env.int("MAX_REDO", default=2)  # corrections demandées avant reprise par Claude
MAX_SUBTASKS = env.int("MAX_SUBTASKS", default=20)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"orchestrator": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")}},
}
