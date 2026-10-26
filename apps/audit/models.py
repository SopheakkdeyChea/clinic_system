from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Append-only record of reads and writes on sensitive data.

    The database itself refuses UPDATE, DELETE and TRUNCATE (see migration 0002).
    """

    id = models.BigAutoField(primary_key=True)
    at = models.DateTimeField(auto_now_add=True)
    branch = models.ForeignKey(
        "core.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    action = models.CharField(max_length=60)  # 'auth.login', 'staff_request.approve', ...
    object_type = models.CharField(max_length=60)
    object_id = models.BigIntegerField(null=True, blank=True)
    patient_id = models.BigIntegerField(null=True, blank=True)  # set for anything touching a patient
    changes = models.JSONField(null=True, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, null=True)

    class Meta:
        db_table = "audit_log"
        indexes = [
            models.Index(fields=["object_type", "object_id", "-at"], name="audit_log_object_ix"),
            models.Index(fields=["actor", "-at"], name="audit_log_actor_ix"),
            models.Index(
                fields=["patient_id", "-at"],
                name="audit_log_patient_ix",
                condition=models.Q(patient_id__isnull=False),
            ),
            models.Index(fields=["-at"], name="audit_log_at_ix"),
        ]
        ordering = ["-at", "-id"]
