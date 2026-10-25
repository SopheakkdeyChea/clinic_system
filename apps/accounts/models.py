import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from apps.accounts.constants import LEVELS, MODULES, USERNAME_REGEX
from apps.core.models import BaseModel, LiveManager


class Role(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=40, unique=True)
    name_en = models.CharField(max_length=100)
    name_km = models.CharField(max_length=100, blank=True, null=True)
    description = models.TextField(blank=True, null=True)
    is_system = models.BooleanField(default=False)  # system roles cannot be deleted
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "role"

    def __str__(self):
        return self.code


class RolePermission(models.Model):
    """Access level of one role on one module (the matrix on the Settings screen)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="permissions")
    module = models.CharField(max_length=30, choices=[(m, m) for m in MODULES])
    level = models.CharField(max_length=10, choices=[(lv, lv) for lv in LEVELS])
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "role_permission"
        constraints = [
            models.UniqueConstraint(fields=["role", "module"], name="role_permission_uq"),
            models.CheckConstraint(condition=Q(module__in=MODULES), name="role_permission_module_ck"),
            models.CheckConstraint(condition=Q(level__in=LEVELS), name="role_permission_level_ck"),
        ]


class UserManager(LiveManager, BaseUserManager):
    use_in_migrations = False

    def create_user(self, username, password, *, branch, kind="staff", role=None, **extra):
        user = self.model(username=username.strip().lower(), branch=branch, kind=kind, role=role, **extra)
        user.set_password(password)
        user.save()
        return user


class User(AbstractBaseUser, BaseModel):
    """Login account for staff and patients. Everyone signs in with username + password."""

    class Kind(models.TextChoices):
        STAFF = "staff"
        PATIENT = "patient"

    class Status(models.TextChoices):
        ACTIVE = "active"
        SUSPENDED = "suspended"
        DISABLED = "disabled"

    # AbstractBaseUser fields, renamed to match the ERD column names
    password = models.CharField(max_length=255, db_column="password_hash")
    last_login = models.DateTimeField(null=True, blank=True, db_column="last_login_at")

    kind = models.CharField(max_length=10, choices=Kind.choices)
    # Stored lowercase (check constraint) so it behaves case-insensitively.
    username = models.CharField(max_length=32)
    role = models.ForeignKey(Role, null=True, blank=True, on_delete=models.PROTECT, related_name="users")
    email = models.EmailField(blank=True, null=True)
    phone = models.CharField(max_length=30, blank=True, null=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    must_change_password = models.BooleanField(default=False)
    password_changed_at = models.DateTimeField(null=True, blank=True)
    terms_accepted_at = models.DateTimeField(null=True, blank=True)
    terms_version = models.CharField(max_length=20, blank=True, null=True)
    locale = models.CharField(max_length=2, default="en", choices=[("en", "en"), ("km", "km")])
    failed_login_count = models.IntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS: list = []
    objects = UserManager()
    all_objects = models.Manager()

    class Meta:
        db_table = "app_user"
        constraints = [
            models.UniqueConstraint(
                fields=["username"],
                condition=Q(deleted_at__isnull=True),
                name="app_user_username_uq",
            ),
            models.CheckConstraint(
                condition=Q(username__regex=USERNAME_REGEX) & Q(username=Lower("username")),
                name="app_user_username_format",
            ),
            models.CheckConstraint(
                condition=(Q(kind="staff", role__isnull=False) | Q(kind="patient", role__isnull=True)),
                name="app_user_kind_fields",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["active", "suspended", "disabled"]),
                name="app_user_status_ck",
            ),
        ]
        indexes = [models.Index(fields=["role"], name="app_user_role_ix")]

    @property
    def is_active(self):
        return self.status == self.Status.ACTIVE and self.deleted_at is None

    @property
    def is_staff_user(self):
        return self.kind == self.Kind.STAFF

    def __str__(self):
        return self.username


class StaffProfile(BaseModel):
    user = models.OneToOneField(User, on_delete=models.PROTECT, related_name="staff_profile")
    full_name = models.CharField(max_length=200)
    name_km = models.CharField(max_length=200, blank=True, null=True)
    phone = models.CharField(max_length=30, blank=True, null=True)

    class Meta:
        db_table = "staff_profile"


class InviteCode(BaseModel):
    """Code an admin hands out so a new staff member can request access."""

    code = models.CharField(max_length=40, unique=True)
    role = models.ForeignKey(
        Role, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )  # optional suggested role
    expires_at = models.DateTimeField(null=True, blank=True)
    max_uses = models.IntegerField(default=1)
    used_count = models.IntegerField(default=0)
    active = models.BooleanField(default=True)

    class Meta:
        db_table = "invite_code"
        constraints = [
            models.CheckConstraint(condition=Q(max_uses__gt=0), name="invite_code_max_uses_ck"),
            models.CheckConstraint(condition=Q(used_count__gte=0), name="invite_code_used_ck"),
            models.CheckConstraint(
                condition=Q(used_count__lte=models.F("max_uses")), name="invite_code_limit_ck"
            ),
        ]


class StaffRequest(BaseModel):
    """Staff sign-up waiting for admin approval. Approval creates the user."""

    class Status(models.TextChoices):
        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"

    full_name = models.CharField(max_length=200)
    username = models.CharField(max_length=32)
    email = models.EmailField(blank=True, null=True)
    phone = models.CharField(max_length=30, blank=True, null=True)
    password_hash = models.CharField(max_length=255)  # copied to the user on approval
    requested_role = models.ForeignKey(
        Role, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    invite_code = models.ForeignKey(InviteCode, on_delete=models.PROTECT, related_name="requests")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    approved_role = models.ForeignKey(
        Role, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reject_reason = models.TextField(blank=True, null=True)
    created_user = models.OneToOneField(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    terms_accepted_at = models.DateTimeField()
    terms_version = models.CharField(max_length=20, blank=True, null=True)

    class Meta:
        db_table = "staff_request"
        constraints = [
            models.UniqueConstraint(
                fields=["username"],
                condition=Q(status="pending", deleted_at__isnull=True),
                name="staff_request_pending_username_uq",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="pending", reviewed_at__isnull=True)
                    | Q(
                        status="approved",
                        reviewed_at__isnull=False,
                        approved_role__isnull=False,
                        created_user__isnull=False,
                    )
                    | Q(status="rejected", reviewed_at__isnull=False)
                ),
                name="staff_request_review_ck",
            ),
        ]


class AuthSession(models.Model):
    """One row per refresh token, so a session can be revoked and reuse can be detected."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sessions")
    refresh_jti = models.CharField(max_length=64, unique=True)
    remember = models.BooleanField(default=False)
    user_agent = models.CharField(max_length=300, blank=True, null=True)
    ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "auth_session"
        indexes = [
            models.Index(fields=["user"], condition=Q(revoked_at__isnull=True), name="auth_session_user_ix"),
        ]
