from .base import *  # noqa: F401,F403
from .base import MIDDLEWARE

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL = "memory://"
# ROUTING_FILE : copie temporaire par test (voir conftest.py)
OPENROUTER_API_KEY = "test-openrouter-key"
CLAUDE_FALLBACKS = "default"
MAX_REDO = 2
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
MIDDLEWARE = [m for m in MIDDLEWARE if not m.startswith("whitenoise.")]  # pas de fichiers statiques collectés en test
