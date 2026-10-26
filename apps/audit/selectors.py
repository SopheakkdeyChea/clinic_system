from apps.audit.models import AuditLog


def audit_logs(filters: dict):
    """Audit rows, newest first, narrowed by the validated filters of AuditLogFilterSerializer."""
    qs = AuditLog.objects.select_related("actor")
    if "action" in filters:
        qs = qs.filter(action__startswith=filters["action"])
    if "object_type" in filters:
        qs = qs.filter(object_type=filters["object_type"])
    if "object_id" in filters:
        qs = qs.filter(object_id=filters["object_id"])
    if "actor" in filters:
        qs = qs.filter(actor_id=filters["actor"])
    if "patient" in filters:
        qs = qs.filter(patient_id=filters["patient"])
    if "from_" in filters:
        qs = qs.filter(at__gte=filters["from_"])
    if "to" in filters:
        qs = qs.filter(at__lte=filters["to"])
    return qs
