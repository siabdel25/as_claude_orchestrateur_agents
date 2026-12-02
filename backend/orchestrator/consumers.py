from channels.generic.websocket import AsyncJsonWebsocketConsumer


def group_name(mission_id):
    return f"mission_{mission_id}"


class MissionConsumer(AsyncJsonWebsocketConsumer):
    """Flux en direct d'une mission. Lecture seule : le client ne fait qu'écouter."""

    async def connect(self):
        self.group = group_name(self.scope["url_route"]["kwargs"]["pk"])
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.group, self.channel_name)

    async def mission_event(self, event):
        await self.send_json(event["data"])
