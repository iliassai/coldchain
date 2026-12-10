from django.urls import path

from . import api, views

urlpatterns = [
    # API mesures
    path("api/", api.DList.as_view(), name="api_list"),
    path("api", api.Dlist, name="api_list_compat"),
    path("api/post", api.Dhtviews.as_view(), name="api_post"),
    path("latest/", views.latest_json, name="latest_json"),

    # Dashboard / graphes
    path("", views.dashboard, name="dashboard"),
    path("graph_temp/", views.graph_temp, name="graph_temp"),
    path("graph_hum/", views.graph_hum, name="graph_hum"),

    # Incidents (API + pages)
    path("incident/status/", api.IncidentStatus.as_view(), name="incident_status"),
    path("incident/update/", api.IncidentUpdateOperator.as_view(), name="incident_update"),
    path("incident/archive/", views.incident_archive, name="incident_archive"),
    path("incident/<int:pk>/", views.incident_detail, name="incident_detail"),
]
