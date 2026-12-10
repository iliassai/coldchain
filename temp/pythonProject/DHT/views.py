from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render

from .models import Dht11, Incident


def dashboard(request):
    """Page principale du dashboard (données chargées via JS)."""
    return render(request, "dashboard.html")


def latest_json(request):
    """Dernière mesure DHT11 en JSON."""
    last = Dht11.objects.order_by("-dt").values("temp", "hum", "dt").first()
    if not last:
        return JsonResponse({"detail": "no data"}, status=404)
    return JsonResponse(
        {
            "temperature": last["temp"],
            "humidity": last["hum"],
            "timestamp": last["dt"].isoformat() if last["dt"] else None,
        }
    )


def graph_temp(request):
    return render(request, "graph_temp.html")


def graph_hum(request):
    return render(request, "graph_hum.html")


def incident_archive(request):
    """Archive des incidents fermés."""
    incidents = Incident.objects.filter(is_open=False).order_by("-end_at", "-start_at")
    return render(request, "incident_archive.html", {"incidents": incidents})


def incident_detail(request, pk):
    """Détail d'un incident."""
    incident = get_object_or_404(Incident, pk=pk)
    return render(request, "incident_detail.html", {"incident": incident})
