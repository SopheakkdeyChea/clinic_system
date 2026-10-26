from rest_framework import serializers

from apps.audit.models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    actor_username = serializers.CharField(source="actor.username", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "at",
            "actor",
            "actor_username",
            "action",
            "object_type",
            "object_id",
            "patient_id",
            "changes",
            "ip",
        ]
        read_only_fields = fields


class AuditLogFilterSerializer(serializers.Serializer):
    """Query string of GET /audit/. Bad values answer 400 instead of failing in the database."""

    action = serializers.CharField(required=False)
    object_type = serializers.CharField(required=False)
    object_id = serializers.IntegerField(required=False, min_value=1)
    actor = serializers.IntegerField(required=False, min_value=1)
    patient = serializers.IntegerField(required=False, min_value=1)
    # `from` is a Python keyword, so the field is declared as from_ and read from "from".
    from_ = serializers.DateTimeField(required=False, label="from")
    to = serializers.DateTimeField(required=False)

    def to_internal_value(self, data):
        data = {("from_" if k == "from" else k): v for k, v in data.items() if v != ""}
        return super().to_internal_value(data)
