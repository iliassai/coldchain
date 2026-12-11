from datetime import datetime

from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.authentication import BasicAuthentication, SessionAuthentication
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AuditEvent
from .permissions import IsAdministrator
from .serializers import AuditEventSerializer


class AuditEventPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


def _query_datetime(request, name):
    raw = request.query_params.get(name)
    if raw is None:
        return None
    value = parse_datetime(raw)
    if value is None or not isinstance(value, datetime):
        raise ValidationError({name: "Use an ISO 8601 datetime."})
    if timezone.is_naive(value):
        raise ValidationError({name: "Datetime must include a timezone."})
    return value


class AuditEventListView(APIView):
    """Read-only audit journal. Only the administrator role may read it."""

    authentication_classes = (SessionAuthentication, BasicAuthentication)
    permission_classes = (IsAuthenticated, IsAdministrator)

    def get(self, request):
        after = _query_datetime(request, "from")
        before = _query_datetime(request, "to")
        if after and before and after > before:
            raise ValidationError({"from": "Must be earlier than or equal to 'to'."})

        queryset = AuditEvent.objects.select_related("actor")

        action = request.query_params.get("action")
        if action:
            queryset = queryset.filter(action=action)
        object_type = request.query_params.get("object_type")
        if object_type:
            queryset = queryset.filter(object_type=object_type)
        object_id = request.query_params.get("object_id")
        if object_id:
            queryset = queryset.filter(object_id=object_id)
        actor = request.query_params.get("actor")
        if actor:
            if not actor.isdigit():
                raise ValidationError({"actor": "Use a user ID."})
            queryset = queryset.filter(actor_id=int(actor))
        if after:
            queryset = queryset.filter(occurred_at__gte=after)
        if before:
            queryset = queryset.filter(occurred_at__lte=before)

        paginator = AuditEventPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(AuditEventSerializer(page, many=True).data)
