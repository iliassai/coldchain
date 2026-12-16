from django.urls import path

from audit.views import AuditEventListView
from monitoring.views import (
    AuthCSRFView,
    AuthLoginView,
    AuthLogoutView,
    CurrentUserView,
    IncidentDetailView,
    IncidentExportView,
    IncidentListView,
    IncidentTimelineView,
    MeasurementExportView,
    MeasurementIngestView,
    NotificationAcknowledgeView,
    NotificationCommentView,
    RefrigeratorDetailView,
    RefrigeratorListView,
    RefrigeratorMeasurementHistoryView,
    RefrigeratorMeasurementSummaryView,
    SensorCreateView,
    SensorUpdateView,
    ThresholdPolicyCreateView,
)
from monitoring.health import live, ready

from . import api, views

urlpatterns = [
    path("api/v1/health/live/", live, name="health-live"),
    path("api/v1/health/ready/", ready, name="health-ready"),
    path('test/', views.test),
    path("api/get", api.Dlist, name='json'),
    path("api/post", api.Dhtviews.as_view(), name='json'),
    path("api/v1/ingest/measurements/", MeasurementIngestView.as_view(), name="measurement-ingest"),
    path("api/v1/auth/csrf/", AuthCSRFView.as_view(), name="auth-csrf"),
    path("api/v1/auth/login/", AuthLoginView.as_view(), name="auth-login"),
    path("api/v1/auth/logout/", AuthLogoutView.as_view(), name="auth-logout"),
    path("api/v1/users/me/", CurrentUserView.as_view(), name="current-user"),
    path("api/v1/refrigerators/", RefrigeratorListView.as_view(), name="refrigerator-list"),
    path("api/v1/refrigerators/<uuid:refrigerator_id>/", RefrigeratorDetailView.as_view(), name="refrigerator-detail"),
    path(
        "api/v1/refrigerators/<uuid:refrigerator_id>/measurements/summary/",
        RefrigeratorMeasurementSummaryView.as_view(),
        name="refrigerator-measurement-summary",
    ),
    path(
        "api/v1/refrigerators/<uuid:refrigerator_id>/measurements/",
        RefrigeratorMeasurementHistoryView.as_view(),
        name="refrigerator-measurements",
    ),
    path(
        "api/v1/refrigerators/<uuid:refrigerator_id>/sensors/",
        SensorCreateView.as_view(),
        name="sensor-create",
    ),
    path(
        "api/v1/refrigerators/<uuid:refrigerator_id>/threshold-policies/",
        ThresholdPolicyCreateView.as_view(),
        name="refrigerator-threshold-policy-create",
    ),
    path("api/v1/sensors/<uuid:sensor_id>/", SensorUpdateView.as_view(), name="sensor-update"),
    path("api/v1/threshold-policies/", ThresholdPolicyCreateView.as_view(), name="threshold-policy-create"),
    path("api/v1/exports/measurements.csv", MeasurementExportView.as_view(), name="measurement-export"),
    path("api/v1/exports/incidents.csv", IncidentExportView.as_view(), name="incident-export"),
    path("api/v1/incidents/", IncidentListView.as_view(), name="incident-list"),
    path("api/v1/incidents/<uuid:incident_id>/", IncidentDetailView.as_view(), name="incident-detail"),
    path("api/v1/incidents/<uuid:incident_id>/timeline/", IncidentTimelineView.as_view(), name="incident-timeline"),
    path(
        "api/v1/notifications/<uuid:notification_id>/acknowledgements/",
        NotificationAcknowledgeView.as_view(),
        name="notification-acknowledge",
    ),
    path(
        "api/v1/notifications/<uuid:notification_id>/comments/",
        NotificationCommentView.as_view(),
        name="notification-comments",
    ),
    path("api/v1/audit-events/", AuditEventListView.as_view(), name="audit-event-list"),
]
