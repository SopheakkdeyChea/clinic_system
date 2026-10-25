from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.constants import LEVELS, MODULES, REQUESTABLE_ROLES
from apps.accounts.models import InviteCode, Role, StaffRequest, User
from apps.accounts.password_policy import validate_password_policy, validate_username
from apps.accounts.selectors import permission_matrix


# --------------------------------------------------------------------------- auth
class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=64)
    password = serializers.CharField(max_length=128, trim_whitespace=False)
    remember = serializers.BooleanField(default=False)


class RefreshSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(required=False, allow_blank=True)


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)

    def validate(self, attrs):
        user = self.context["request"].user
        validate_password_policy_for(attrs["new_password"], user, "new_password")
        return attrs


def validate_password_policy_for(password, user, field):
    try:
        validate_password_policy(password, user.kind, user.username)
    except serializers.ValidationError as exc:
        raise serializers.ValidationError({field: exc.detail}) from exc


class MeSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "kind",
            "full_name",
            "email",
            "phone",
            "locale",
            "role",
            "permissions",
            "must_change_password",
            "status",
        ]
        read_only_fields = [f for f in fields if f != "locale"]

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_role(self, user):
        return user.role.code if user.role_id else None

    @extend_schema_field(serializers.DictField(child=serializers.CharField()))
    def get_permissions(self, user):
        return permission_matrix(user.role) if user.role_id else {}

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_full_name(self, user):
        profile = getattr(user, "staff_profile", None)
        return profile.full_name if profile else None


# --------------------------------------------------------------------------- staff sign-up
class StaffRequestCreateSerializer(serializers.Serializer):
    full_name = serializers.CharField(max_length=200)
    username = serializers.CharField(max_length=64)
    password = serializers.CharField(trim_whitespace=False, write_only=True)
    requested_role = serializers.ChoiceField(choices=REQUESTABLE_ROLES)
    invite_code = serializers.CharField(max_length=40)
    email = serializers.EmailField(required=False, allow_blank=True, allow_null=True)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True, allow_null=True)
    accept_terms = serializers.BooleanField()
    terms_version = serializers.CharField(max_length=20, required=False)

    def validate_username(self, value):
        return validate_username(value)

    def validate_accept_terms(self, value):
        if value is not True:
            raise serializers.ValidationError("You must accept the terms to continue.")
        return value

    def validate(self, attrs):
        errors = {}
        try:
            validate_password_policy(attrs["password"], "staff", attrs.get("username", ""))
        except serializers.ValidationError as exc:
            errors["password"] = exc.detail
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class StaffRequestSerializer(serializers.ModelSerializer):
    requested_role = serializers.SlugRelatedField(slug_field="code", read_only=True)
    approved_role = serializers.SlugRelatedField(slug_field="code", read_only=True)
    reviewed_by = serializers.SlugRelatedField(slug_field="username", read_only=True)
    invite_code = serializers.CharField(source="invite_code.code", read_only=True)

    class Meta:
        model = StaffRequest
        fields = [
            "id",
            "full_name",
            "username",
            "email",
            "phone",
            "requested_role",
            "status",
            "approved_role",
            "reviewed_by",
            "reviewed_at",
            "reject_reason",
            "invite_code",
            "created_at",
        ]
        read_only_fields = fields


class ApproveSerializer(serializers.Serializer):
    role = serializers.CharField(required=False, allow_blank=True)  # defaults to requested role


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)


# --------------------------------------------------------------------------- users and roles
class UserListSerializer(serializers.ModelSerializer):
    role = serializers.SlugRelatedField(slug_field="code", read_only=True)
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "kind",
            "full_name",
            "email",
            "phone",
            "role",
            "status",
            "last_login",
            "must_change_password",
            "created_at",
        ]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_full_name(self, user):
        profile = getattr(user, "staff_profile", None)
        return profile.full_name if profile else None


class UserUpdateSerializer(serializers.Serializer):
    role = serializers.CharField(required=False)
    status = serializers.ChoiceField(choices=[c for c, _ in User.Status.choices], required=False)


class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ["code", "name_en", "name_km", "is_system", "permissions"]
        read_only_fields = fields

    @extend_schema_field(serializers.DictField(child=serializers.CharField()))
    def get_permissions(self, role):
        return permission_matrix(role)


class RolePermissionsSerializer(serializers.Serializer):
    """{"billing": "view", "reports": "none", ...}. Send only the modules to change."""

    def to_internal_value(self, data):
        if not isinstance(data, dict) or not data:
            raise serializers.ValidationError(
                {"non_field_errors": ['Send an object like {"billing": "view"}.']}
            )
        errors = {}
        for module, level in data.items():
            if module not in MODULES:
                errors[module] = ["Unknown module."]
            elif level not in LEVELS:
                errors[module] = ["Level must be none, view or edit."]
        if errors:
            raise serializers.ValidationError(errors)
        return dict(data)


class InviteCodeSerializer(serializers.ModelSerializer):
    role = serializers.SlugRelatedField(slug_field="code", read_only=True)

    class Meta:
        model = InviteCode
        fields = ["id", "code", "role", "expires_at", "max_uses", "used_count", "active", "created_at"]
        read_only_fields = fields


class InviteCodeCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=40, required=False, allow_blank=True)
    role = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    max_uses = serializers.IntegerField(min_value=1, max_value=1000, default=1)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)


class InviteCodeUpdateSerializer(serializers.Serializer):
    active = serializers.BooleanField(required=False)
    max_uses = serializers.IntegerField(min_value=1, max_value=1000, required=False)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)


__all__ = ["settings"]
