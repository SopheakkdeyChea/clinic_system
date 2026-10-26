from rest_framework import generics

from apps.audit.selectors import audit_logs
from apps.audit.serializers import AuditLogFilterSerializer, AuditLogSerializer
from apps.core.permissions import module_permission


class AuditLogListView(generics.ListAPIView):
    """Who did what. Needs the Settings module (Admin by default). Read only."""

    serializer_class = AuditLogSerializer
    permission_classes = [module_permission("settings", write="edit")]

    def get_queryset(self):
        filters = AuditLogFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return audit_logs(filters.validated_data)
