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
    "daphne",  # runserver ASGI (WebSocket) en développement
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "channels",
    "orchestrator",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # fichiers statiques (interface /admin) servis par Django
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
    # Connexion obligatoire : session (interface Vue, avec CSRF) ou jeton (API, scripts, ligne de commande distante).
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_THROTTLE_RATES": {"login": env("LOGIN_THROTTLE", default="10/min")},
}

# Sessions : cookie HttpOnly (défaut Django), SameSite=Lax ; jeton CSRF lisible par l'interface (cookie csrftoken).
SESSION_COOKIE_AGE = env.int("SESSION_COOKIE_AGE", default=12 * 3600)
CSRF_COOKIE_SAMESITE = "Lax"

# --- Celery -------------------------------------------------------------
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = None
CELERY_TASK_DEFAULT_QUEUE = "celery"
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = env.int("CELERY_TASK_TIME_LIMIT", default=1800)

# --- Django Channels (WebSocket) ----------------------------------------
# Sans CHANNEL_REDIS_URL : couche en mémoire (suffisante pour un seul processus, ex. tests ou CLI).
CHANNEL_REDIS_URL = env("CHANNEL_REDIS_URL", default="")


def channel_layers(redis_url):
    if not redis_url:
        return {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    # redis-py >= 6 fixe un délai de socket de 5 s, égal à l'attente bloquante (BZPOPMIN) de channels_redis :
    # sans délai plus long, chaque WebSocket inactive tombe en "Timeout reading from redis" toutes les 5 s.
    host = {"address": redis_url, "socket_timeout": 30}
    return {"default": {"BACKEND": "channels_redis.core.RedisChannelLayer", "CONFIG": {"hosts": [host]}}}


CHANNEL_LAYERS = channel_layers(CHANNEL_REDIS_URL)

# --- Orchestrateur ------------------------------------------------------
ROUTING_FILE = env("ROUTING_FILE", default=str(BASE_DIR / "config" / "routing.yaml"))
ARTIFACTS_DIR = env("ARTIFACTS_DIR", default=str(BASE_DIR / "artifacts"))

OLLAMA_URL = env("OLLAMA_URL", default="http://localhost:11434/v1")
# Contexte par défaut des modèles locaux (jetons) ; chaque modèle peut avoir le sien (num_ctx dans routing.yaml).
# Mesuré sur RTX 3060 12 Go : 16k tient entièrement en VRAM jusqu'aux modèles 14B en Q4.
OLLAMA_NUM_CTX = env.int("OLLAMA_NUM_CTX", default=16384)
# Réflexion des modèles locaux qui « pensent » (Qwen 3.5…) : coupée par défaut, sinon elle peut remplir
# tout le contexte avant la réponse. true / false ; vide = comportement du modèle.
_think = env("OLLAMA_THINK", default="false").strip().lower()
OLLAMA_THINK = None if _think == "" else _think in ("1", "true", "yes", "oui")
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
# Types de sous-tâches confiés aux workflows ComfyUI (modèles « comfy:… » du panier local), jamais à un modèle de texte.
MEDIA_KINDS = set(env.list("MEDIA_KINDS", default=["image", "video", "audio", "music"]))
# Longueur maximale du résultat d'une dépendance recopié dans la consigne d'une sous-tâche suivante.
DEP_RESULT_CHARS = env.int("DEP_RESULT_CHARS", default=6000)
ASSEMBLE_RESULT_CHARS = env.int("ASSEMBLE_RESULT_CHARS", default=12000)
# Fichiers des missions : texte d'un fichier recopié dans une consigne, pages de PDF envoyées à un modèle de vision.
FILE_TEXT_CHARS = env.int("FILE_TEXT_CHARS", default=20000)
MAX_VISION_PAGES = env.int("MAX_VISION_PAGES", default=4)
MAX_UPLOAD_MB = env.int("MAX_UPLOAD_MB", default=50)
DATA_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_MB * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# --- ComfyUI (profil docker compose "comfy") ---------------------------
COMFY_URL = env("COMFY_URL", default="")  # vide = ComfyUI désactivé
COMFY_TIMEOUT = env.int("COMFY_TIMEOUT", default=1800)  # secondes par job (vidéo : plusieurs minutes)
BENCHMARKS_DIR = env("BENCHMARKS_DIR", default=str(BASE_DIR / "config" / "benchmarks"))
WORKFLOWS_DIR = env("WORKFLOWS_DIR", default=str(BASE_DIR / "config" / "workflows"))
GPU_VRAM_MB = env.int("GPU_VRAM_MB", default=12288)  # RTX 3060 12 Go

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"orchestrator": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")}},
}
