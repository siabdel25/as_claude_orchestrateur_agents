from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

FORBIDDEN = 4403


def group_name(mission_id):
    return f"mission_{mission_id}"


class MissionConsumer(AsyncJsonWebsocketConsumer):
    """Flux en direct d'une mission. Lecture seule : le client ne fait qu'écouter."""

    group = None

    async def connect(self):
        pk = self.scope["url_route"]["kwargs"]["pk"]
        if not await self.allowed(self.scope.get("user"), pk):
            await self.close(code=FORBIDDEN)  # sans session, ou mission d'un autre utilisateur
            return
        self.group = group_name(pk)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    @database_sync_to_async
    def allowed(self, user, pk):
        from .models import Mission

        if user is None or not user.is_authenticated:
            return False
        missions = Mission.objects.filter(pk=pk)
        return missions.exists() if user.is_staff else missions.filter(owner=user).exists()

    async def disconnect(self, code):
        if self.group:
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def mission_event(self, event):
        await self.send_json(event["data"])
