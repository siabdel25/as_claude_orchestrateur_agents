import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "harness.settings.dev")
# Semaine 2 : ProtocolTypeRouter + WebSocket (Django Channels).
application = get_asgi_application()
