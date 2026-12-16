# jobs/viewsets/dice_viewset.py
from jobs.dice import roll_parameters, roll_event
from utils.permissions import IsRenbloodAdmin
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response

class DiceViewSet(viewsets.ViewSet):
    permission_classes = [IsRenbloodAdmin]

    @action(detail=False, methods=['post'], url_path='roll')
    def roll(self, request):
        """
        POST /stats/dice/roll/
        Lance le dé et broadcast via Channels.
        """
        params = roll_parameters(request.data)
        if params is None:
            return Response({"code": "INVALID_ROLL"}, status=400)
        event = roll_event(*params)
        async_to_sync(get_channel_layer().group_send)("dice_room", event)
        return Response({"result": event["value"]}, status=status.HTTP_200_OK)
