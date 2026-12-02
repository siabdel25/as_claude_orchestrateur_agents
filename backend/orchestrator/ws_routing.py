from django.urls import path

from .consumers import MissionConsumer

websocket_urlpatterns = [path("ws/missions/<int:pk>/", MissionConsumer.as_asgi())]
