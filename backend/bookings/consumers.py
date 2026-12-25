from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from bookings.live import group_name
from catalog.access import visible_events


class SeatMapConsumer(AsyncJsonWebsocketConsumer):
    """Sends seat changes of one event. The full map comes from REST."""

    async def connect(self):
        self.event_id = self.scope["url_route"]["kwargs"]["event_id"]
        if await self.current_version() is None:
            await self.close()  # before accept(), so the browser gets HTTP 403
            return
        await self.channel_layer.group_add(group_name(self.event_id), self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(group_name(self.event_id), self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        # The only thing a browser may say. The answer proves the line is alive and reveals missed messages.
        if text_data == "ping":
            await self.send_json({"type": "pong", "version": await self.current_version()})

    async def seats_changed(self, message):
        await self.send_json({"type": "seats", "version": message["version"], "seats": message["seats"]})

    @database_sync_to_async
    def current_version(self) -> int | None:
        user = self.scope["user"]
        if not user.is_authenticated:
            return None
        return visible_events(user).filter(pk=self.event_id).values_list("seat_version", flat=True).first()
