from django.urls import path
from monitoring.views import (
    IncidentDetailView,
    IncidentListView,
    IncidentTimelineView,
    MeasurementIngestView,
    NotificationAcknowledgeView,
    NotificationCommentView,
)

from . import api, views

urlpatterns = [
    path('test/', views.test),
    path("api/get", api.Dlist, name='json'),
    path("api/post", api.Dhtviews.as_view(), name='json'),
    path("api/v1/ingest/measurements/", MeasurementIngestView.as_view(), name="measurement-ingest"),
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
]
