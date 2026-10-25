from rest_framework import generics

from apps.audit.models import AuditLog
from apps.audit.serializers import AuditLogSerializer
from apps.core.permissions import module_permission


class AuditLogListView(generics.ListAPIView):
    """Who did what. Needs the Settings module (Admin by default). Read only."""

    serializer_class = AuditLogSerializer
    permission_classes = [module_permission("settings", write="edit")]

    def get_queryset(self):
        qs = AuditLog.objects.select_related("actor").all()
        p = self.request.query_params
        if p.get("action"):
            qs = qs.filter(action__startswith=p["action"])
        if p.get("object_type"):
            qs = qs.filter(object_type=p["object_type"])
        if p.get("object_id"):
            qs = qs.filter(object_id=p["object_id"])
        if p.get("actor"):
            qs = qs.filter(actor_id=p["actor"])
        if p.get("patient"):
            qs = qs.filter(patient_id=p["patient"])
        if p.get("from"):
            qs = qs.filter(at__gte=p["from"])
        if p.get("to"):
            qs = qs.filter(at__lte=p["to"])
        return qs
