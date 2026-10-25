from apps.audit.models import AuditLog
from apps.core.utils import client_ip, user_agent


def record(
    action: str,
    *,
    request=None,
    actor=None,
    obj=None,
    object_type: str | None = None,
    object_id=None,
    patient_id=None,
    changes: dict | None = None,
    branch=None,
):
    """Write one audit row. Call it inside the same transaction as the change.

    Never put secrets (passwords, tokens, national IDs) in `changes`.
    """
    if actor is None and request is not None:
        user = getattr(request, "user", None)
        actor = user if getattr(user, "is_authenticated", False) else None
    if obj is not None:
        object_type = object_type or obj._meta.db_table
        object_id = object_id or getattr(obj, "pk", None)
        branch = branch or getattr(obj, "branch", None)
    if branch is None and actor is not None:
        branch = getattr(actor, "branch", None)
    return AuditLog.objects.create(
        action=action,
        actor=actor,
        branch=branch,
        object_type=object_type or "-",
        object_id=object_id,
        patient_id=patient_id,
        changes=changes,
        ip=client_ip(request),
        user_agent=user_agent(request),
    )
