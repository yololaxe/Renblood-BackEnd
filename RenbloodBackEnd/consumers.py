import asyncio
import json
from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from pymongo.errors import PyMongoError
from jobs.dice import DiceError, get_stream, public_event, publish_roll, roll_parameters, verified_viewer, visible_to_web


@database_sync_to_async
def snapshot(after):
    return get_stream().read(after)


@database_sync_to_async
def authenticate(token, admin=False):
    return verified_viewer(token, admin)


@database_sync_to_async
def publish(data, viewer):
    return publish_roll(data, viewer)


class DiceConsumer(AsyncJsonWebsocketConsumer):
    viewer = None
    cursor = None
    task = None

    async def connect(self):
        await self.accept()
        try:
            self.cursor, _ = await snapshot(None)
        except PyMongoError:
            await self.send_json({"type": "dice_error", "code": "TABLE_UNAVAILABLE"})
            await self.close(code=1011)
            return
        self.direct = set()
        await self.send_json({"type": "dice_ready"})
        self.task = asyncio.create_task(self.feed())

    async def disconnect(self, close_code):
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass

    async def feed(self):
        delay = 1
        while True:
            await asyncio.sleep(delay)
            try:
                cursor, events = await snapshot(self.cursor)
                for event in events:
                    if event["id"] not in self.direct and visible_to_web(event, self.viewer):
                        await self.send_json(public_event(event))
                    self.direct.discard(event["id"])
                self.cursor = cursor
                delay = 1
            except PyMongoError:
                delay = min(15, delay * 2)

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        if not text_data or len(text_data) > 16384:
            return
        try:
            data = json.loads(text_data)
        except (ValueError, RecursionError):
            return
        if not isinstance(data, dict):
            return
        if data.get("type") == "subscribe":
            try:
                self.viewer = await authenticate(data.get("token")) if data.get("token") else None
                await self.send_json({"type": "dice_subscribed", "private": self.viewer is not None, "subscription": data.get("subscription")})
            except DiceError as exc:
                self.viewer = None
                await self.send_json({"type": "dice_error", "code": str(exc)})
            return
        if data.get("type") != "roll":
            return
        try:
            if roll_parameters(data) is None:
                raise DiceError("INVALID_ROLL")
            viewer = await authenticate(data.get("token"), True)
            event = await publish(data, viewer)
            self.viewer = viewer
            if not hasattr(self, "direct"):
                self.direct = set()
            self.direct.add(event["id"])
            if len(self.direct) > 128:
                self.direct.clear()
                self.direct.add(event["id"])
            await self.send_json(public_event(event))
        except DiceError as exc:
            await self.send_json({"type": "dice_error", "code": str(exc)})
        except PyMongoError:
            await self.send_json({"type": "dice_error", "code": "TABLE_UNAVAILABLE"})
