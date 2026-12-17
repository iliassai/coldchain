from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from math import ceil
from uuid import UUID

from django.conf import settings
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.db import transaction
from django.db.models import Q
from django.http import StreamingHttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import serializers, status
from rest_framework.authentication import BasicAuthentication, SessionAuthentication
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.services import record_audit_event

from .authentication import SensorCredentialAuthentication
from .exports import (
    INCIDENT_HEADER,
    MEASUREMENT_HEADER,
    csv_stream,
    incident_rows,
    measurement_rows,
)
from .permissions import IsSensorCredential
from .serializers import (
    IncidentAcknowledgementSerializer,
    IncidentCommentCreateSerializer,
    IncidentCommentSerializer,
    IncidentNotificationSerializer,
    IncidentSerializer,
    LegacyMeasurementIngestSerializer,
    LegacyMeasurementResponseSerializer,
    LoginSerializer,
    MeasurementHistorySerializer,
    MeasurementIngestSerializer,
    MeasurementSerializer,
    RefrigeratorDetailSerializer,
    RefrigeratorListSerializer,
    RefrigeratorWriteSerializer,
    SensorSummarySerializer,
    SensorWriteSerializer,
    ThresholdPolicySerializer,
    ThresholdPolicyWriteSerializer,
    UserSerializer,
)
from .models import (
    Incident,
    IncidentAcknowledgement,
    IncidentComment,
    IncidentNotification,
    Measurement,
    Refrigerator,
    Sensor,
)
from .permissions import IsHumanOperator
from .services import record_measurement, replace_threshold_policy


class NotificationConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This notification cannot be acknowledged in its current state."
    default_code = "notification_conflict"


class IncidentPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class DefaultPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class HumanOperatorAPIView(APIView):
    authentication_classes = (SessionAuthentication, BasicAuthentication)
    permission_classes = (IsAuthenticated, IsHumanOperator)


def _may_view_history(user):
    return user.is_superuser or user.role == "CEO"


def _may_view_measurement_history(user):
    return user.is_authenticated


def _may_manage_business(user):
    return user.is_superuser or user.role == "CEO"


def _may_view_incidents(user):
    return user.is_superuser or user.role in {"TECH", "MANAGER", "CEO"}


def _include_test_data(request):
    value = request.query_params.get("include_test", "false").lower()
    if value not in {"true", "false", "1", "0"}:
        raise ValidationError({"include_test": "Use true or false."})
    return value in {"true", "1"}


def _accessible_incidents(user, *, include_test=False):
    queryset = Incident.objects.all().select_related(
        "refrigerator", "sensor", "threshold_policy", "trigger_measurement", "resolution_measurement"
    )
    if not include_test:
        queryset = queryset.filter(is_test=False)
    if not _may_view_history(user):
        queryset = queryset.filter(status=Incident.Status.OPEN)
    return queryset


def _accessible_notifications(user, *, include_test=False):
    queryset = IncidentNotification.objects.all().select_related(
        "incident", "recipient", "incident__refrigerator"
    )
    if not include_test:
        queryset = queryset.filter(incident__is_test=False)
    if not _may_view_history(user):
        queryset = queryset.filter(
            Q(incident__status=Incident.Status.OPEN)
            | Q(recipient=user, trigger_type=IncidentNotification.TriggerType.MEASUREMENT)
        )
    return queryset


def _query_datetime(request, name):
    raw = request.query_params.get(name)
    if raw is None:
        return None
    value = parse_datetime(raw)
    if value is None:
        raise ValidationError({name: "Use an ISO 8601 datetime."})
    if timezone.is_naive(value):
        raise ValidationError({name: "Datetime must include a timezone."})
    return value


def _query_datetime_range(request):
    after = _query_datetime(request, "from")
    before = _query_datetime(request, "to")
    if (after is None) != (before is None):
        raise ValidationError({"from": "Provide both 'from' and 'to', or omit both to export all rows."})
    if after and before and after > before:
        raise ValidationError({"from": "Must be earlier than or equal to 'to'."})
    return after, before


def _summary_bucket_seconds(duration_seconds):
    target = max(20 * 60, duration_seconds / 60)
    intervals = (20 * 60, 30 * 60, 60 * 60, 2 * 60 * 60, 3 * 60 * 60,
                 6 * 60 * 60, 12 * 60 * 60, 24 * 60 * 60, 2 * 24 * 60 * 60,
                 7 * 24 * 60 * 60, 14 * 24 * 60 * 60)
    return next((interval for interval in intervals if interval >= target),
                ceil(target / (30 * 24 * 60 * 60)) * 30 * 24 * 60 * 60)


def _measurement_summary(values):
    ordered = sorted(values)
    count = len(ordered)
    middle = count // 2
    median = ordered[middle] if count % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    precision = Decimal("0.01")
    return {
        "count": count,
        "average": str((sum(ordered, Decimal("0")) / count).quantize(precision, rounding=ROUND_HALF_UP)),
        "median": str(median.quantize(precision, rounding=ROUND_HALF_UP)),
        "min": str(ordered[0]),
        "max": str(ordered[-1]),
    }


def _query_uuid(request, name):
    raw = request.query_params.get(name)
    if not raw:
        return None
    try:
        return UUID(raw)
    except ValueError:
        raise ValidationError({name: "Use a UUID."}) from None


def _query_choice(request, name, choices):
    raw = request.query_params.get(name)
    if not raw:
        return None
    if raw not in choices:
        raise ValidationError({name: f"Choose one of: {', '.join(choices)}."})
    return raw


def _export_filename(prefix):
    return f"{prefix}-{timezone.now().strftime('%Y%m%dT%H%M%SZ')}.csv"


def _guard_export_size(queryset):
    limit = getattr(settings, "EXPORT_MAX_ROWS", 100000)
    if queryset[limit:limit + 1].exists():
        raise ValidationError(
            f"Export is too large; narrow the filters (maximum {limit} rows)."
        )
    return queryset[:limit]


class IncidentListView(HumanOperatorAPIView):
    def get(self, request):
        if not _may_view_incidents(request.user):
            raise PermissionDenied("An operator profile is required to view incidents.")
        include_test = _include_test_data(request)
        queryset = _accessible_incidents(request.user, include_test=include_test).order_by("-started_at")
        status_filter = request.query_params.get("status", Incident.Status.OPEN)
        if status_filter not in Incident.Status.values:
            raise ValidationError({"status": "Choose OPEN or RESOLVED."})
        if status_filter == Incident.Status.RESOLVED and not _may_view_history(request.user):
            raise PermissionDenied("Your role can only view open incidents.")
        queryset = queryset.filter(status=status_filter)

        kind = request.query_params.get("kind")
        if kind:
            if kind not in Incident.Kind.values:
                raise ValidationError({"kind": "Unknown incident kind."})
            queryset = queryset.filter(kind=kind)
        refrigerator = request.query_params.get("refrigerator")
        if refrigerator:
            try:
                refrigerator = UUID(refrigerator)
            except ValueError:
                raise ValidationError({"refrigerator": "Use a refrigerator UUID."}) from None
            queryset = queryset.filter(refrigerator_id=refrigerator)

        started_after = _query_datetime(request, "from")
        started_before = _query_datetime(request, "to")
        if started_after and started_before and started_after > started_before:
            raise ValidationError({"from": "Must be earlier than or equal to 'to'."})
        if started_after:
            queryset = queryset.filter(started_at__gte=started_after)
        if started_before:
            queryset = queryset.filter(started_at__lte=started_before)

        paginator = IncidentPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(IncidentSerializer(page, many=True).data)


class IncidentDetailView(HumanOperatorAPIView):
    def get(self, request, incident_id):
        if not _may_view_incidents(request.user):
            raise PermissionDenied("An operator profile is required to view incidents.")
        incident = get_object_or_404(
            _accessible_incidents(request.user, include_test=_include_test_data(request)), pk=incident_id
        )
        return Response(IncidentSerializer(incident).data)


class IncidentTimelineView(HumanOperatorAPIView):
    def get(self, request, incident_id):
        if not _may_view_incidents(request.user):
            raise PermissionDenied("An operator profile is required to view incidents.")
        incident = get_object_or_404(
            _accessible_incidents(request.user, include_test=_include_test_data(request)), pk=incident_id
        )
        date_field = serializers.DateTimeField()
        serialized_incident = IncidentSerializer(incident).data
        events = [
            {
                "type": "opened",
                "occurred_at": date_field.to_representation(incident.started_at),
                "_sort_at": incident.started_at,
                "data": {
                    "trigger_measurement": serialized_incident["trigger_measurement"],
                    "threshold_policy": serialized_incident["threshold_policy"],
                },
            }
        ]
        notifications = incident.notifications.select_related("recipient").prefetch_related(
            "acknowledgements__user", "comments__author"
        )
        for notification in notifications:
            events.append({
                "type": "notification",
                "occurred_at": date_field.to_representation(notification.scheduled_for),
                "_sort_at": notification.scheduled_for,
                "data": IncidentNotificationSerializer(notification).data,
            })
            for acknowledgement in notification.acknowledgements.all():
                events.append({
                    "type": "acknowledged",
                    "occurred_at": date_field.to_representation(acknowledgement.acknowledged_at),
                    "_sort_at": acknowledgement.acknowledged_at,
                    "data": IncidentAcknowledgementSerializer(acknowledgement).data,
                })
            for comment in notification.comments.all():
                events.append({
                    "type": "commented",
                    "occurred_at": date_field.to_representation(comment.created_at),
                    "_sort_at": comment.created_at,
                    "data": IncidentCommentSerializer(comment).data,
                })
            if notification.acknowledgement_status == IncidentNotification.AcknowledgementStatus.MISSED:
                events.append({
                    "type": "missed",
                    "occurred_at": date_field.to_representation(notification.missed_at),
                    "_sort_at": notification.missed_at,
                    "data": {"notification": str(notification.pk), "recipient": str(notification.recipient_id)},
                })
        if incident.resolved_at:
            events.append({
                "type": "resolved",
                "occurred_at": date_field.to_representation(incident.resolved_at),
                "_sort_at": incident.resolved_at,
                "data": {"resolution_measurement": serialized_incident["resolution_measurement"]},
            })
        events.sort(key=lambda event: (event["_sort_at"], event["type"]))
        for event in events:
            del event["_sort_at"]
        return Response({"incident": serialized_incident, "events": events})


class NotificationAcknowledgeView(HumanOperatorAPIView):
    def post(self, request, notification_id):
        if request.user.role not in {"TECH", "MANAGER", "CEO"}:
            raise PermissionDenied("An operator profile is required to acknowledge notifications.")
        expired = False
        with transaction.atomic():
            notification = get_object_or_404(
                _accessible_notifications(
                    request.user, include_test=_include_test_data(request)
                ).select_for_update(),
                pk=notification_id,
            )
            if notification.recipient_id != request.user.pk:
                raise PermissionDenied("Only the notification recipient can acknowledge it.")
            acknowledgement = IncidentAcknowledgement.objects.filter(
                notification=notification, user=request.user
            ).first()
            if acknowledgement:
                created = False
            elif notification.acknowledgement_status != IncidentNotification.AcknowledgementStatus.PENDING:
                raise NotificationConflict("This notification is no longer awaiting acknowledgement.")
            elif notification.delivery_status != IncidentNotification.DeliveryStatus.SENT:
                raise NotificationConflict("This notification has not been sent.")
            elif notification.acknowledgement_deadline <= timezone.now():
                notification.acknowledgement_status = IncidentNotification.AcknowledgementStatus.MISSED
                notification.missed_at = timezone.now()
                notification.save(update_fields=("acknowledgement_status", "missed_at"))
                expired = True
            elif (notification.incident.status != Incident.Status.OPEN
                    and notification.trigger_type != IncidentNotification.TriggerType.MEASUREMENT):
                raise NotificationConflict("The incident is no longer open.")
            else:
                acknowledgement = IncidentAcknowledgement.objects.create(
                    notification=notification, user=request.user
                )
                notification.acknowledgement_status = IncidentNotification.AcknowledgementStatus.ACKNOWLEDGED
                notification.save(update_fields=("acknowledgement_status",))
                created = True
                record_audit_event(
                    actor=request.user,
                    action="incident.acknowledged",
                    object_type="incident",
                    object_id=notification.incident_id,
                    metadata={
                        "notification": str(notification.pk),
                        "escalation_level": notification.escalation_level,
                    },
                )
        if expired:
            return Response({"detail": "The acknowledgement window has expired."}, status=409)
        return Response(
            IncidentAcknowledgementSerializer(acknowledgement).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class NotificationCommentView(HumanOperatorAPIView):
    def post(self, request, notification_id):
        if request.user.role not in {"TECH", "MANAGER", "CEO"}:
            raise PermissionDenied("An operator profile is required to comment on incidents.")
        serializer = IncidentCommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            notification = get_object_or_404(
                _accessible_notifications(
                    request.user, include_test=_include_test_data(request)
                ).select_for_update(),
                pk=notification_id,
            )
            if notification.recipient_id != request.user.pk:
                raise PermissionDenied("Only the notification recipient can comment on it.")
            acknowledged = IncidentAcknowledgement.objects.filter(
                notification=notification, user=request.user
            ).exists()
            if not acknowledged:
                raise NotificationConflict("Acknowledge the notification before adding a comment.")
            comment = IncidentComment.objects.create(
                notification=notification,
                author=request.user,
                body=serializer.validated_data["body"],
            )
            record_audit_event(
                actor=request.user,
                action="incident.commented",
                object_type="incident",
                object_id=notification.incident_id,
                metadata={
                    "notification": str(notification.pk),
                    "comment": str(comment.pk),
                },
            )
        return Response(IncidentCommentSerializer(comment).data, status=status.HTTP_201_CREATED)


class MeasurementIngestView(APIView):
    authentication_classes = (SensorCredentialAuthentication,)
    permission_classes = (IsSensorCredential,)

    def post(self, request):
        serializer = MeasurementIngestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        measurement, created = record_measurement(
            sensor_id=request.auth.sensor_id,
            external_id=data["external_id"],
            temperature=data["temperature"],
            humidity=data.get("humidity"),
            measured_at=data.get("measured_at"),
        )
        return Response(
            MeasurementSerializer(measurement).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class LegacyMeasurementIngestView(APIView):
    """Compatibility adapter for the old temp/hum payload at /api/post."""

    authentication_classes = (SensorCredentialAuthentication,)
    permission_classes = (IsSensorCredential,)

    def post(self, request):
        external_id = request.headers.get("Idempotency-Key", "").strip()
        if not external_id:
            raise ValidationError({"Idempotency-Key": "This header is required for safe retries."})
        if len(external_id) > 128:
            raise ValidationError({"Idempotency-Key": "Must be at most 128 characters."})

        serializer = LegacyMeasurementIngestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        measurement, created = record_measurement(
            sensor_id=request.auth.sensor_id,
            external_id=external_id,
            temperature=data["temp"],
            humidity=data.get("hum"),
        )
        return Response(
            LegacyMeasurementResponseSerializer(measurement).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


@method_decorator(ensure_csrf_cookie, name="dispatch")
class AuthCSRFView(APIView):
    """Issue the CSRF cookie/token that the browser login flow requires."""

    authentication_classes = ()
    permission_classes = ()

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


@method_decorator(csrf_protect, name="dispatch")
class AuthLoginView(APIView):
    """Sign in a human operator with a Django session."""

    authentication_classes = ()
    permission_classes = ()

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(
            request,
            username=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        if user is None:
            return Response(
                {"detail": "Invalid email or password."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        auth_login(request._request, user)
        return Response(UserSerializer(user).data)


class AuthLogoutView(APIView):
    """End the current browser session."""

    authentication_classes = (SessionAuthentication, BasicAuthentication)
    permission_classes = (IsAuthenticated, IsHumanOperator)

    def post(self, request):
        auth_logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentUserView(APIView):
    """Identity and role for the signed-in operator.

    Session-only: browsers cache HTTP Basic credentials across logout, which
    would silently re-authenticate this endpoint and bypass the login form.
    Sensor principals authenticate but are rejected by IsHumanOperator with 403.
    """

    authentication_classes = (SessionAuthentication, SensorCredentialAuthentication)
    permission_classes = (IsAuthenticated, IsHumanOperator)

    def get_authenticate_header(self, request):
        # Keep 401 for the SPA without a Basic challenge, which opens the browser login dialog.
        return "Session"

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class RefrigeratorListView(HumanOperatorAPIView):
    def get(self, request):
        queryset = Refrigerator.objects.prefetch_related("sensors").order_by("name")
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(RefrigeratorListSerializer(page, many=True).data)

    def post(self, request):
        if not _may_manage_business(request.user):
            raise PermissionDenied("Your role cannot create refrigerators.")
        serializer = RefrigeratorWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            refrigerator = serializer.save()
            record_audit_event(
                actor=request.user,
                action="refrigerator.created",
                object_type="refrigerator",
                object_id=refrigerator.pk,
                metadata={
                    "name": refrigerator.name,
                    "location": refrigerator.location,
                    "is_active": refrigerator.is_active,
                },
            )
        return Response(
            RefrigeratorDetailSerializer(refrigerator).data, status=status.HTTP_201_CREATED
        )


class RefrigeratorDetailView(HumanOperatorAPIView):
    def get(self, request, refrigerator_id):
        refrigerator = get_object_or_404(
            Refrigerator.objects.prefetch_related("sensors"), pk=refrigerator_id
        )
        return Response(RefrigeratorDetailSerializer(refrigerator).data)

    def patch(self, request, refrigerator_id):
        if not _may_manage_business(request.user):
            raise PermissionDenied("Your role cannot update refrigerators.")
        refrigerator = get_object_or_404(Refrigerator, pk=refrigerator_id)
        serializer = RefrigeratorWriteSerializer(
            refrigerator, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            refrigerator = serializer.save()
            record_audit_event(
                actor=request.user,
                action="refrigerator.updated",
                object_type="refrigerator",
                object_id=refrigerator.pk,
                metadata={
                    "changed_fields": sorted(serializer.validated_data.keys()),
                    "name": refrigerator.name,
                    "location": refrigerator.location,
                    "is_active": refrigerator.is_active,
                },
            )
        return Response(RefrigeratorDetailSerializer(refrigerator).data)


class SensorCreateView(HumanOperatorAPIView):
    def post(self, request, refrigerator_id):
        if not _may_manage_business(request.user):
            raise PermissionDenied("Your role cannot create sensors.")
        refrigerator = get_object_or_404(Refrigerator, pk=refrigerator_id)
        serializer = SensorWriteSerializer(
            data=request.data, context={"refrigerator": refrigerator}
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            sensor = serializer.save(refrigerator=refrigerator)
            record_audit_event(
                actor=request.user,
                action="sensor.created",
                object_type="sensor",
                object_id=sensor.pk,
                metadata={
                    "refrigerator": str(refrigerator.pk),
                    "name": sensor.name,
                    "is_active": sensor.is_active,
                },
            )
        return Response(SensorSummarySerializer(sensor).data, status=status.HTTP_201_CREATED)


class SensorUpdateView(HumanOperatorAPIView):
    def patch(self, request, sensor_id):
        if not _may_manage_business(request.user):
            raise PermissionDenied("Your role cannot update sensors.")
        sensor = get_object_or_404(Sensor.objects.select_related("refrigerator"), pk=sensor_id)
        serializer = SensorWriteSerializer(sensor, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            sensor = serializer.save()
            record_audit_event(
                actor=request.user,
                action="sensor.updated",
                object_type="sensor",
                object_id=sensor.pk,
                metadata={
                    "changed_fields": sorted(serializer.validated_data.keys()),
                    "refrigerator": str(sensor.refrigerator_id),
                    "name": sensor.name,
                    "is_active": sensor.is_active,
                },
            )
        return Response(SensorSummarySerializer(sensor).data)


class ThresholdPolicyCreateView(HumanOperatorAPIView):
    def post(self, request, refrigerator_id=None):
        if not _may_manage_business(request.user):
            raise PermissionDenied("Your role cannot configure thresholds.")
        refrigerator = (
            get_object_or_404(Refrigerator, pk=refrigerator_id) if refrigerator_id else None
        )
        serializer = ThresholdPolicyWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            policy, replaced = replace_threshold_policy(
                refrigerator=refrigerator,
                min_temperature=data["min_temperature"],
                max_temperature=data["max_temperature"],
                effective_from=data.get("effective_from"),
                actor=request.user,
            )
            record_audit_event(
                actor=request.user,
                action="threshold_policy.created",
                object_type="threshold_policy",
                object_id=policy.pk,
                metadata={
                    "scope": f"refrigerator:{refrigerator.pk}" if refrigerator else "global",
                    "min_temperature": str(policy.min_temperature),
                    "max_temperature": str(policy.max_temperature),
                    "effective_from": policy.effective_from.isoformat(),
                    "replaced_policy": str(replaced.pk) if replaced else None,
                },
            )
        return Response(ThresholdPolicySerializer(policy).data, status=status.HTTP_201_CREATED)


class RefrigeratorMeasurementHistoryView(HumanOperatorAPIView):
    def get(self, request, refrigerator_id):
        refrigerator = get_object_or_404(Refrigerator, pk=refrigerator_id)
        if not _may_view_measurement_history(request.user):
            raise PermissionDenied("Your role can only view the latest readings.")

        include_test = _include_test_data(request)
        measured_after = _query_datetime(request, "from")
        measured_before = _query_datetime(request, "to")
        if measured_after and measured_before and measured_after > measured_before:
            raise ValidationError({"from": "Must be earlier than or equal to 'to'."})

        queryset = Measurement.objects.filter(sensor__refrigerator=refrigerator).select_related("sensor")
        if not include_test:
            queryset = queryset.filter(is_test=False)
        if measured_after:
            queryset = queryset.filter(measured_at__gte=measured_after)
        if measured_before:
            queryset = queryset.filter(measured_at__lte=measured_before)
        queryset = queryset.order_by("measured_at", "received_at")

        paginator = DefaultPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(MeasurementHistorySerializer(page, many=True).data)


class RefrigeratorMeasurementSummaryView(HumanOperatorAPIView):
    def get(self, request, refrigerator_id):
        refrigerator = get_object_or_404(Refrigerator, pk=refrigerator_id)
        if not _may_view_measurement_history(request.user):
            raise PermissionDenied("Your role can only view the latest readings.")

        measured_after = _query_datetime(request, "from")
        measured_before = _query_datetime(request, "to")
        if measured_after is None or measured_before is None:
            raise ValidationError({"from": "Both 'from' and 'to' are required."})
        if measured_after > measured_before:
            raise ValidationError({"from": "Must be earlier than or equal to 'to'."})

        bucket_seconds = _summary_bucket_seconds((measured_before - measured_after).total_seconds())
        bucket_count = max(1, ceil((measured_before - measured_after).total_seconds() / bucket_seconds))
        include_test = _include_test_data(request)
        queryset = Measurement.objects.filter(
            sensor__refrigerator=refrigerator,
            measured_at__gte=measured_after,
            measured_at__lte=measured_before,
        )
        if not include_test:
            queryset = queryset.filter(is_test=False)

        buckets = {}
        count = 0
        readings = queryset.order_by("measured_at", "received_at").values_list(
            "measured_at", "temperature", "humidity"
        ).iterator(chunk_size=2000)
        for measured_at, temperature, humidity in readings:
            index = min(
                int((measured_at - measured_after).total_seconds() // bucket_seconds),
                bucket_count - 1,
            )
            bucket = buckets.get(index)
            if bucket is None:
                bucket = {
                    "start": measured_after + timedelta(seconds=index * bucket_seconds),
                    "end": min(measured_after + timedelta(seconds=(index + 1) * bucket_seconds), measured_before),
                    "count": 0,
                    "temperatures": [],
                    "temperature_first_at": None,
                    "temperature_last_at": None,
                    "humidities": [],
                    "humidity_first_at": None,
                    "humidity_last_at": None,
                }
                buckets[index] = bucket
            bucket["count"] += 1
            bucket["temperatures"].append(temperature)
            bucket["temperature_first_at"] = bucket["temperature_first_at"] or measured_at
            bucket["temperature_last_at"] = measured_at
            if humidity is not None:
                bucket["humidities"].append(humidity)
                bucket["humidity_first_at"] = bucket["humidity_first_at"] or measured_at
                bucket["humidity_last_at"] = measured_at
            count += 1

        date_field = serializers.DateTimeField()
        results = []
        for bucket in buckets.values():
            temperature = _measurement_summary(bucket["temperatures"])
            temperature["first_at"] = date_field.to_representation(bucket["temperature_first_at"])
            temperature["last_at"] = date_field.to_representation(bucket["temperature_last_at"])
            humidity = _measurement_summary(bucket["humidities"]) if bucket["humidities"] else None
            if humidity is not None:
                humidity["first_at"] = date_field.to_representation(bucket["humidity_first_at"])
                humidity["last_at"] = date_field.to_representation(bucket["humidity_last_at"])
            results.append({
                "start": date_field.to_representation(bucket["start"]),
                "end": date_field.to_representation(bucket["end"]),
                "count": bucket["count"],
                "temperature": temperature,
                "humidity": humidity,
            })
        return Response({"count": count, "bucket_seconds": bucket_seconds, "results": results})


class MeasurementExportView(HumanOperatorAPIView):
    def get(self, request):
        if not _may_view_history(request.user):
            raise PermissionDenied("Your role cannot export measurement history.")

        include_test = _include_test_data(request)
        refrigerator_id = _query_uuid(request, "refrigerator")
        sensor_id = _query_uuid(request, "sensor")
        measured_after, measured_before = _query_datetime_range(request)

        queryset = Measurement.objects.select_related("sensor__refrigerator").order_by(
            "measured_at", "received_at"
        )
        if not include_test:
            queryset = queryset.filter(is_test=False)
        if refrigerator_id:
            queryset = queryset.filter(sensor__refrigerator_id=refrigerator_id)
        if sensor_id:
            queryset = queryset.filter(sensor_id=sensor_id)
        if measured_after:
            queryset = queryset.filter(measured_at__gte=measured_after)
        if measured_before:
            queryset = queryset.filter(measured_at__lte=measured_before)
        queryset = _guard_export_size(queryset)

        response = StreamingHttpResponse(
            csv_stream(MEASUREMENT_HEADER, measurement_rows(queryset)),
            content_type="text/csv; charset=utf-8",
        )
        response["Content-Disposition"] = f'attachment; filename="{_export_filename("measurements")}"'
        return response


class IncidentExportView(HumanOperatorAPIView):
    def get(self, request):
        if not _may_view_history(request.user):
            raise PermissionDenied("Your role cannot export incident history.")

        include_test = _include_test_data(request)
        refrigerator_id = _query_uuid(request, "refrigerator")
        status_filter = _query_choice(request, "status", Incident.Status.values)
        kind = _query_choice(request, "kind", Incident.Kind.values)
        started_after, started_before = _query_datetime_range(request)

        queryset = Incident.objects.select_related(
            "refrigerator",
            "sensor",
            "trigger_measurement",
            "resolution_measurement",
            "threshold_policy",
        ).order_by("started_at")
        if not include_test:
            queryset = queryset.filter(is_test=False)
        if refrigerator_id:
            queryset = queryset.filter(refrigerator_id=refrigerator_id)
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        if kind:
            queryset = queryset.filter(kind=kind)
        if started_after:
            queryset = queryset.filter(started_at__gte=started_after)
        if started_before:
            queryset = queryset.filter(started_at__lte=started_before)
        queryset = _guard_export_size(queryset)

        response = StreamingHttpResponse(
            csv_stream(INCIDENT_HEADER, incident_rows(queryset)),
            content_type="text/csv; charset=utf-8",
        )
        response["Content-Disposition"] = f'attachment; filename="{_export_filename("incidents")}"'
        return response
