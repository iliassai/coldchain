import uuid

from django.contrib import admin
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import path, reverse

from .forms import TestMeasurementForm
from .models import Incident, Measurement, Refrigerator, Sensor, ThresholdPolicy
from .services import ThresholdNotConfigured, record_measurement


@admin.register(Refrigerator)
class RefrigeratorAdmin(admin.ModelAdmin):
    list_display = ("name", "location", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "location")


@admin.register(Sensor)
class SensorAdmin(admin.ModelAdmin):
    list_display = ("name", "refrigerator", "is_active", "last_seen_at")
    list_filter = ("is_active", "refrigerator")
    search_fields = ("name", "refrigerator__name")


@admin.register(ThresholdPolicy)
class ThresholdPolicyAdmin(admin.ModelAdmin):
    list_display = ("refrigerator", "min_temperature", "max_temperature", "effective_from", "effective_to", "created_by")
    list_filter = ("refrigerator",)
    readonly_fields = ("scope_key", "created_at")

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return self.readonly_fields
        return tuple(field.name for field in obj._meta.fields if field.name != "effective_to")


@admin.register(Measurement)
class MeasurementAdmin(admin.ModelAdmin):
    list_display = ("sensor", "temperature", "humidity", "measured_at", "received_at", "is_test")
    list_filter = ("is_test", "sensor__refrigerator")
    search_fields = ("external_id", "sensor__name", "sensor__refrigerator__name")
    readonly_fields = tuple(field.name for field in Measurement._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    change_list_template = "admin/monitoring/incident/change_list.html"
    list_display = ("refrigerator", "kind", "status", "started_at", "resolved_at", "sensor", "is_test")
    list_filter = ("is_test", "kind", "status", "refrigerator")
    search_fields = ("refrigerator__name", "sensor__name")
    readonly_fields = tuple(field.name for field in Incident._meta.fields)

    def get_urls(self):
        custom_urls = [
            path(
                "simulate-reading/",
                self.admin_site.admin_view(self.simulate_reading_view),
                name="monitoring_incident_simulate_reading",
            )
        ]
        return custom_urls + super().get_urls()

    def simulate_reading_view(self, request):
        if not self.has_view_or_change_permission(request):
            from django.core.exceptions import PermissionDenied

            raise PermissionDenied

        if request.method == "POST":
            form = TestMeasurementForm(request.POST)
            if form.is_valid():
                sensor = form.cleaned_data["sensor"]
                try:
                    measurement, _created = record_measurement(
                        sensor_id=sensor.pk,
                        external_id=f"admin-test-{uuid.uuid4()}",
                        temperature=form.cleaned_data["temperature"],
                        humidity=form.cleaned_data["humidity"],
                        is_test=True,
                    )
                except ThresholdNotConfigured as exc:
                    form.add_error(None, str(exc.detail))
                else:
                    state = "opened or kept open" if Incident.objects.filter(
                        refrigerator=sensor.refrigerator,
                        is_test=True,
                        status=Incident.Status.OPEN,
                    ).exists() else "resolved or remained in range"
                    messages.success(
                        request,
                        f"Test reading {measurement.temperature} °C recorded; test incident {state}. "
                        "Live measurements and incidents were not changed.",
                    )
                    return redirect(reverse("admin:monitoring_incident_changelist"))
        else:
            form = TestMeasurementForm()

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Simulate a test temperature reading",
            "form": form,
        }
        return render(request, "admin/monitoring/incident/simulate_reading.html", context)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
