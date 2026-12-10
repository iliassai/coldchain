from django.utils import timezone
from rest_framework import generics
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Dht11, Incident
from .serializers import Dht11Serializer, IncidentSerializer

MIN_OK = 2
MAX_OK = 8


@api_view(["GET"])
def Dlist(request):
    """Compatibilité: ancien endpoint qui renvoie toutes les mesures."""
    all_data = Dht11.objects.all().order_by("-dt")
    data = Dht11Serializer(all_data, many=True).data
    return Response({"data": data})


class DList(generics.ListAPIView):
    queryset = Dht11.objects.all().order_by("-dt")
    serializer_class = Dht11Serializer


class Dhtviews(generics.CreateAPIView):
    queryset = Dht11.objects.all()
    serializer_class = Dht11Serializer

    def perform_create(self, serializer):
        obj = serializer.save()

        t = obj.temp
        if t is None:
            return

        is_incident = t < MIN_OK or t > MAX_OK
        incident = Incident.objects.filter(is_open=True).order_by("-start_at").first()

        if is_incident:
            if incident is None:
                incident = Incident.objects.create(is_open=True, counter=0, max_temp=t)
            incident.counter += 1
            if incident.max_temp is None or t > incident.max_temp:
                incident.max_temp = t
            incident.save()
        elif incident is not None:
            incident.is_open = False
            incident.end_at = timezone.now()
            incident.save()


class IncidentStatus(APIView):
    def get(self, request):
        incident = Incident.objects.filter(is_open=True).order_by("-start_at").first()
        if not incident:
            return Response({"is_open": False, "counter": 0})
        return Response(IncidentSerializer(incident).data)


class IncidentUpdateOperator(APIView):
    def post(self, request):
        """Body: {"op": 1|2|3, "ack": bool, "comment": "..."}"""
        try:
            op = int(request.data.get("op", 1))
        except (TypeError, ValueError):
            return Response({"error": "invalid operator"}, status=400)

        ack = bool(request.data.get("ack", False))
        comment = request.data.get("comment", "") or ""

        incident = Incident.objects.filter(is_open=True).order_by("-start_at").first()
        if not incident:
            return Response({"error": "no open incident"}, status=400)

        now = timezone.now()
        if op == 1:
            incident.op1_ack = ack
            incident.op1_comment = comment
            incident.op1_saved_at = now
        elif op == 2:
            incident.op2_ack = ack
            incident.op2_comment = comment
            incident.op2_saved_at = now
        elif op == 3:
            incident.op3_ack = ack
            incident.op3_comment = comment
            incident.op3_saved_at = now
        else:
            return Response({"error": "invalid operator"}, status=400)

        incident.save()
        return Response(IncidentSerializer(incident).data)
