import uuid
from datetime import timedelta

from django.contrib import admin
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import path, reverse
from django.utils import timezone

from audit.mixins import AuditedModelAdminMixin
from audit.services import record_audit_event

from .forms import TestMeasurementForm, ThresholdPolicyReplaceForm
from .models import Incident, IncidentNotification, Measurement, Refrigerator, ThresholdPolicy
from .services import (
    ThresholdNotConfigured,
    record_measurement,
    replace_threshold_policy,
)


@admin.register(Refrigerator)
class RefrigeratorAdmin(AuditedModelAdminMixin, admin.ModelAdmin):
    audit_object_type = "refrigerator"
    audit_metadata_fields = ("name", "location", "is_active")
    list_display = ("name", "location", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("name", "location")


@admin.register(ThresholdPolicy)
class ThresholdPolicyAdmin(AuditedModelAdminMixin, admin.ModelAdmin):
    audit_object_type = "threshold_policy"
    audit_metadata_fields = (
        "refrigerator",
        "min_temperature",
        "max_temperature",
        "effective_from",
        "effective_to",
    )
    list_display = ("refrigerator", "min_temperature", "max_temperature", "effective_from", "effective_to", "created_by")
    list_filter = ("refrigerator",)
    readonly_fields = ("scope_key", "created_at", "created_by")

    def get_readonly_fields(self, request, obj=None):
        if obj is None:
            return self.readonly_fields
        return tuple(field.name for field in obj._meta.fields if field.name != "effective_to")

    def get_urls(self):
        custom_urls = [
            path(
                "add/",
                self.admin_site.admin_view(self.add_policy_view),
                name="monitoring_thresholdpolicy_add",
            ),
        ]
        return custom_urls + super().get_urls()

    def add_policy_view(self, request):
        if not self.has_add_permission(request):
            raise PermissionDenied

        if request.method == "POST":
            form = ThresholdPolicyReplaceForm(request.POST)
            if form.is_valid():
                data = form.cleaned_data
                with transaction.atomic():
                    policy, replaced = replace_threshold_policy(
                        refrigerator=data["refrigerator"],
                        min_temperature=data["min_temperature"],
                        max_temperature=data["max_temperature"],
                        effective_from=data["effective_from"],
                        actor=request.user,
                    )
                    record_audit_event(
                        actor=request.user,
                        action="threshold_policy.created",
                        object_type="threshold_policy",
                        object_id=policy.pk,
                        metadata={
                            "scope": f"refrigerator:{data['refrigerator'].pk}"
                            if data["refrigerator"]
                            else "global",
                            "min_temperature": str(policy.min_temperature),
                            "max_temperature": str(policy.max_temperature),
                            "effective_from": policy.effective_from.isoformat(),
                            "replaced_policy": str(replaced.pk) if replaced else None,
                        },
                    )
                suffix = " The previous policy for this scope was closed." if replaced else ""
                self.message_user(
                    request,
                    f"Threshold policy {policy.min_temperature}–{policy.max_temperature} °C created.{suffix}",
                    messages.SUCCESS,
                )
                return redirect(reverse("admin:monitoring_thresholdpolicy_changelist"))
        else:
            form = ThresholdPolicyReplaceForm()

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Create threshold policy",
            "form": form,
        }
        return render(request, "admin/monitoring/thresholdpolicy/add_policy.html", context)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Measurement)
class MeasurementAdmin(admin.ModelAdmin):
    list_display = ("refrigerator", "temperature", "humidity", "measured_at", "received_at", "is_test")
    list_filter = ("is_test", "refrigerator")
    search_fields = ("external_id", "refrigerator__name")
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
    list_display = ("refrigerator", "kind", "status", "started_at", "resolved_at", "is_test")
    list_filter = ("is_test", "kind", "status", "refrigerator")
    search_fields = ("refrigerator__name",)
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
                refrigerator = form.cleaned_data["refrigerator"]
                open_incident = Incident.objects.filter(
                    refrigerator=refrigerator,
                    kind=Incident.Kind.TEMPERATURE_OUT_OF_RANGE,
                    is_test=True,
                    status=Incident.Status.OPEN,
                ).first()
                test_run_id = open_incident.test_run_id if open_incident else None
                if test_run_id is None:
                    test_run_id = uuid.uuid4()
                    if open_incident:
                        open_incident.test_run_id = test_run_id
                        open_incident.save(update_fields=("test_run_id",))
                now = timezone.now()
                try:
                    with transaction.atomic():
                        if open_incident:
                            # Each submitted test reading advances the virtual incident
                            # clock by one normal 20-minute reading interval.
                            reading_count = Measurement.objects.filter(
                                is_test=True, test_run_id=test_run_id
                            ).count()
                            simulated_start = now - timedelta(minutes=20 * max(reading_count, 1))
                            if simulated_start < open_incident.started_at:
                                open_incident.started_at = simulated_start
                                open_incident.save(update_fields=("started_at",))
                        measurement, _created = record_measurement(
                            refrigerator_id=refrigerator.pk,
                            external_id=f"admin-test-{uuid.uuid4()}",
                            temperature=form.cleaned_data["temperature"],
                            humidity=form.cleaned_data["humidity"],
                            measured_at=now,
                            is_test=True,
                            test_run_id=test_run_id,
                        )
                except ThresholdNotConfigured as exc:
                    form.add_error(None, str(exc.detail))
                else:
                    state = "opened or kept open" if Incident.objects.filter(
                        refrigerator=refrigerator,
                        kind=Incident.Kind.TEMPERATURE_OUT_OF_RANGE,
                        is_test=True,
                        status=Incident.Status.OPEN,
                    ).exists() else "resolved or remained in range"
                    messages.success(
                        request,
                        f"Test reading {measurement.temperature} °C recorded; test incident {state}. "
                        "Each test reading advances the test incident by 20 simulated minutes. "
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


@admin.register(IncidentNotification)
class IncidentNotificationAdmin(admin.ModelAdmin):
    list_display = (
        "incident",
        "recipient",
        "escalation_level",
        "scheduled_for",
        "delivery_status",
        "acknowledgement_status",
    )
    list_filter = ("escalation_level", "delivery_status", "acknowledgement_status")
    search_fields = ("incident__refrigerator__name", "recipient__email", "destination")
    readonly_fields = tuple(field.name for field in IncidentNotification._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
