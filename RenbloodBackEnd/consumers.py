import json
from jobs.dice import roll_parameters, roll_event

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer


@database_sync_to_async
def roll_access(token):
    # The ASGI router imports this module before Django loads its models.
    from utils.admin_mfa import admin_mfa_satisfied
    from utils.permissions import verified_token_identity

    identity = verified_token_identity(token)
    if not identity:
        return "AUTH_REQUIRED"
    decoded, player = identity
    if player.rank != "Admin":
        return "ADMIN_REQUIRED"
    return None if admin_mfa_satisfied(decoded) else "MFA_REQUIRED"


class DiceConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        await self.channel_layer.group_add("dice_room", self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard("dice_room", self.channel_name)

    async def receive(self, text_data=None, bytes_data=None, **kwargs):
        if not text_data or len(text_data) > 16384:
            return
        try:
            data = json.loads(text_data)
        except (ValueError, RecursionError):
            return
        if not isinstance(data, dict) or data.get("type") != "roll":
            return
        params = roll_parameters(data)
        if params is None:
            return await self.send_json({"type": "dice_error", "code": "INVALID_ROLL"})
        denial = await roll_access(data.get("token"))
        if denial:
            return await self.send_json({"type": "dice_error", "code": denial})
        await self.channel_layer.group_send("dice_room", roll_event(*params))

    async def dice_rolled(self, event):
        await self.send_json({"type": "dice_result", "value": event["value"]})
