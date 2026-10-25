"""Business rules for accounts. Views stay thin and call these functions.

Notes
* `ServiceError` is returned as an API error without rolling the request transaction
  back, so a failed sign-in still saves its failed-attempt counter. Services therefore
  validate *before* they write (except where a write must survive the error).
* Never put secrets in audit `changes`.
"""

import secrets
import string
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.constants import DEFAULT_PERMISSIONS, LEVELS, MODULES, REQUESTABLE_ROLES
from apps.accounts.models import (
    AuthSession,
    InviteCode,
    Role,
    RolePermission,
    StaffProfile,
    StaffRequest,
    User,
)
from apps.accounts.password_policy import normalize_username, validate_password_policy
from apps.audit import services as audit
from apps.core.errors import ServiceError
from apps.core.models import Branch
from apps.core.utils import client_ip, user_agent

_dummy_hash_cache: list[str] = []


def _dummy_hash() -> str:
    """Hash checked for unknown usernames, so timing does not reveal who exists."""
    if not _dummy_hash_cache:
        _dummy_hash_cache.append(make_password("not-a-real-password"))
    return _dummy_hash_cache[0]


# --------------------------------------------------------------------------- tokens
def issue_tokens(user: User, *, remember: bool, request=None) -> dict:
    lifetimes = settings.AUTH_TOKEN_LIFETIMES[user.kind]
    refresh = RefreshToken.for_user(user)
    refresh["kind"] = user.kind
    refresh.set_exp(lifetime=lifetimes["refresh_remember"] if remember else lifetimes["refresh"])
    access = refresh.access_token
    access.set_exp(lifetime=lifetimes["access"])
    AuthSession.objects.create(
        user=user,
        refresh_jti=refresh["jti"],
        remember=remember,
        user_agent=user_agent(request) or None,
        ip=client_ip(request),
        expires_at=datetime.fromtimestamp(refresh["exp"], tz=UTC),
    )
    return {
        "access": str(access),
        "refresh": str(refresh),
        "access_expires_in": int(lifetimes["access"].total_seconds()),
    }


def revoke_all_sessions(user: User) -> int:
    return AuthSession.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=timezone.now())


# --------------------------------------------------------------------------- sign in
def login(*, username: str, password: str, remember: bool, request=None) -> tuple[User, dict]:
    username = normalize_username(username)
    now = timezone.now()
    user = User.objects.select_related("role").filter(username=username).first()

    if user is None:
        check_password(password, _dummy_hash())
        audit.record(
            "auth.login_failed",
            request=request,
            object_type="app_user",
            changes={"username": username[:32], "reason": "unknown_user"},
        )
        raise ServiceError("invalid_credentials", "Wrong username or password.", 401)

    if user.locked_until and user.locked_until > now:
        audit.record(
            "auth.login_blocked", request=request, actor=user, obj=user, changes={"reason": "locked"}
        )
        raise ServiceError(
            "account_locked",
            "Too many wrong attempts. Try again later or ask an administrator.",
            403,
            {"locked_until": user.locked_until.isoformat()},
        )

    if not user.check_password(password):
        User.all_objects.filter(pk=user.pk).update(failed_login_count=F("failed_login_count") + 1)
        user.refresh_from_db(fields=["failed_login_count"])
        reason = "wrong_password"
        if user.failed_login_count >= settings.LOGIN_MAX_FAILED_ATTEMPTS:
            User.all_objects.filter(pk=user.pk).update(
                failed_login_count=0,
                locked_until=now + timedelta(minutes=settings.LOGIN_LOCK_MINUTES),
            )
            reason = "locked_after_too_many_attempts"
        audit.record("auth.login_failed", request=request, actor=user, obj=user, changes={"reason": reason})
        raise ServiceError("invalid_credentials", "Wrong username or password.", 401)

    if not user.is_active:
        audit.record(
            "auth.login_blocked",
            request=request,
            actor=user,
            obj=user,
            changes={"reason": f"status_{user.status}"},
        )
        raise ServiceError("account_disabled", "Your account is not active. Contact your administrator.", 403)

    User.all_objects.filter(pk=user.pk).update(failed_login_count=0, locked_until=None, last_login=now)
    tokens = issue_tokens(user, remember=remember, request=request)
    audit.record("auth.login", request=request, actor=user, obj=user, changes={"remember": remember})
    return user, tokens


def refresh_tokens(*, refresh_token: str, request=None) -> dict:
    try:
        token = RefreshToken(refresh_token)
    except TokenError as exc:
        raise ServiceError("token_invalid", "Session expired. Sign in again.", 401) from exc

    session = (
        AuthSession.objects.select_for_update(of=("self",))
        .select_related("user__role")
        .filter(refresh_jti=token["jti"])
        .first()
    )
    if session is None:
        raise ServiceError("token_invalid", "Session expired. Sign in again.", 401)
    user = session.user
    if session.revoked_at is not None:
        # A used or revoked refresh token came back: possible theft. End every session.
        revoke_all_sessions(user)
        audit.record("auth.refresh_reuse_detected", request=request, actor=user, obj=user)
        raise ServiceError("token_reused", "Session ended for your safety. Sign in again.", 401)
    if not user.is_active:
        raise ServiceError("token_invalid", "Session expired. Sign in again.", 401)

    session.revoked_at = timezone.now()
    session.save(update_fields=["revoked_at"])
    return issue_tokens(user, remember=session.remember, request=request)


def logout(*, refresh_token: str | None, request=None) -> None:
    if not refresh_token:
        return
    try:
        token = RefreshToken(refresh_token)
    except TokenError:
        return
    session = AuthSession.objects.select_related("user").filter(refresh_jti=token["jti"]).first()
    if session and session.revoked_at is None:
        session.revoked_at = timezone.now()
        session.save(update_fields=["revoked_at"])
        audit.record("auth.logout", request=request, actor=session.user, obj=session.user)


# --------------------------------------------------------------------------- passwords
def change_password(*, user: User, old_password: str, new_password: str, request=None) -> dict:
    if not user.check_password(old_password):
        raise ServiceError(
            "invalid_credentials",
            "The current password is not correct.",
            400,
            {"old_password": ["The current password is not correct."]},
        )
    validate_password_policy(new_password, user.kind, user.username)
    user.set_password(new_password)
    user.must_change_password = False
    user.password_changed_at = timezone.now()
    user.save(update_fields=["password", "must_change_password", "password_changed_at", "updated_at"])
    revoke_all_sessions(user)
    audit.record("auth.password_changed", request=request, actor=user, obj=user)
    return issue_tokens(user, remember=False, request=request)


def _temporary_password() -> str:
    """12 characters that satisfy the staff policy (the strictest one)."""
    pools = [string.ascii_lowercase, string.ascii_uppercase, string.digits, "!@#$%^&*-_"]
    chars = [secrets.choice(p) for p in pools]
    alphabet = "".join(pools)
    chars += [secrets.choice(alphabet) for _ in range(8)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def reset_password(*, actor: User, target: User, request=None) -> str:
    """Set a temporary password. The person must change it at the next sign-in."""
    if actor.pk == target.pk:
        raise ServiceError("cannot_modify_self", "Use change password for your own account.")
    temp = _temporary_password()
    target.set_password(temp)
    target.must_change_password = True
    target.save(update_fields=["password", "must_change_password", "updated_at"])
    revoke_all_sessions(target)
    audit.record("user.reset_password", request=request, actor=actor, obj=target)
    return temp


# --------------------------------------------------------------------------- staff sign-up
@transaction.atomic
def create_staff_request(*, data: dict, request=None) -> StaffRequest:
    now = timezone.now()
    code = (
        InviteCode.objects.select_for_update()
        .select_related("branch")
        .filter(code=data["invite_code"].strip())
        .first()
    )
    if (
        code is None
        or not code.active
        or (code.expires_at and code.expires_at <= now)
        or code.used_count >= code.max_uses
    ):
        raise ServiceError(
            "invite_invalid",
            "This invite code is not valid.",
            400,
            {"invite_code": ["This invite code is not valid."]},
        )

    username = data["username"]
    if (
        User.objects.filter(username=username).exists()
        or StaffRequest.objects.filter(username=username, status="pending").exists()
    ):
        raise ServiceError(
            "username_taken",
            "This username is already taken.",
            400,
            {"username": ["This username is already taken."]},
        )

    role = Role.objects.filter(code=data["requested_role"]).first()
    req = StaffRequest.objects.create(
        branch=code.branch,
        full_name=data["full_name"].strip(),
        username=username,
        email=(data.get("email") or None),
        phone=(data.get("phone") or None),
        password_hash=make_password(data["password"]),
        requested_role=role,
        invite_code=code,
        terms_accepted_at=now,
        terms_version=data.get("terms_version") or settings.TERMS_VERSION,
    )
    InviteCode.all_objects.filter(pk=code.pk).update(used_count=F("used_count") + 1)
    audit.record(
        "staff_request.create",
        request=request,
        obj=req,
        branch=code.branch,
        changes={"username": username, "requested_role": data["requested_role"]},
    )
    return req


def _get_pending_request(request_id) -> StaffRequest:
    req = (
        StaffRequest.objects.select_for_update(of=("self",))
        .select_related("branch", "requested_role")
        .filter(pk=request_id)
        .first()
    )
    if req is None:
        raise NotFound("Request not found.")
    if req.status != StaffRequest.Status.PENDING:
        raise ServiceError("already_reviewed", "This request was already reviewed.", 409)
    return req


@transaction.atomic
def approve_staff_request(*, actor: User, request_id, role_code: str | None, request=None):
    req = _get_pending_request(request_id)
    role = Role.objects.filter(code=role_code).first() if role_code else req.requested_role
    if role is None:
        raise ServiceError(
            "role_required",
            "Choose a role for this person.",
            400,
            {"role": ["Choose a role for this person."]},
        )
    if User.objects.filter(username=req.username).exists():
        raise ServiceError("username_taken", "This username is already taken.", 409)

    user = User(
        branch=req.branch,
        kind=User.Kind.STAFF,
        role=role,
        username=req.username,
        email=req.email,
        phone=req.phone,
        password=req.password_hash,  # already hashed
        terms_accepted_at=req.terms_accepted_at,
        terms_version=req.terms_version,
        password_changed_at=timezone.now(),
        created_by=actor,
    )
    user.save()
    StaffProfile.objects.create(
        branch=req.branch, user=user, full_name=req.full_name, phone=req.phone, created_by=actor
    )
    req.status = StaffRequest.Status.APPROVED
    req.approved_role = role
    req.reviewed_by = actor
    req.reviewed_at = timezone.now()
    req.created_user = user
    req.save()
    audit.record(
        "staff_request.approve",
        request=request,
        actor=actor,
        obj=req,
        changes={
            "username": req.username,
            "role": role.code,
            "requested_role": req.requested_role.code if req.requested_role else None,
        },
    )
    return req


@transaction.atomic
def reject_staff_request(*, actor: User, request_id, reason: str | None, request=None):
    req = _get_pending_request(request_id)
    req.status = StaffRequest.Status.REJECTED
    req.reviewed_by = actor
    req.reviewed_at = timezone.now()
    req.reject_reason = reason or None
    req.save()
    audit.record(
        "staff_request.reject",
        request=request,
        actor=actor,
        obj=req,
        changes={"username": req.username, "reason": reason},
    )
    return req


# --------------------------------------------------------------------------- users and roles
def _active_admin_count(excluding: User | None = None) -> int:
    qs = User.objects.filter(kind="staff", role__code="admin", status="active")
    if excluding is not None:
        qs = qs.exclude(pk=excluding.pk)
    return qs.count()


@transaction.atomic
def update_user(
    *, actor: User, target: User, role_code: str | None = None, status: str | None = None, request=None
) -> User:
    if actor.pk == target.pk:
        raise ServiceError("cannot_modify_self", "You cannot change your own role or status.", 400)
    changes = {}
    new_role = None
    if role_code is not None:
        if target.kind != "staff":
            raise ServiceError("not_staff", "Roles apply to staff accounts only.", 400)
        new_role = Role.objects.filter(code=role_code).first()
        if new_role is None:
            raise ServiceError("role_not_found", "Unknown role.", 400, {"role": ["Unknown role."]})
    losing_admin = (
        target.role is not None
        and target.role.code == "admin"
        and target.status == "active"
        and (
            (new_role is not None and new_role.code != "admin") or (status is not None and status != "active")
        )
    )
    if losing_admin and _active_admin_count(excluding=target) == 0:
        raise ServiceError("last_admin", "There must be at least one active Admin.", 409)

    if new_role is not None and new_role != target.role:
        changes["role"] = [target.role.code if target.role else None, new_role.code]
        target.role = new_role
    if status is not None and status != target.status:
        changes["status"] = [target.status, status]
        target.status = status
    if changes:
        target.save()
        if target.status != "active" or "role" in changes:
            revoke_all_sessions(target)
        audit.record("user.update", request=request, actor=actor, obj=target, changes=changes)
    return target


@transaction.atomic
def set_role_permissions(*, actor: User, role: Role, matrix: dict, request=None) -> dict:
    for module, level in matrix.items():
        if module not in MODULES or level not in LEVELS:
            raise ServiceError("invalid_permission", f"Invalid module or level: {module}.", 400)
    if role.code == "admin" and matrix.get("settings", "edit") != "edit":
        raise ServiceError("admin_lockout", "The Admin role must keep edit access to Settings.", 409)
    current = {p.module: p for p in RolePermission.objects.filter(role=role)}
    diff = {}
    for module, level in matrix.items():
        row = current.get(module)
        if row is None:
            RolePermission.objects.create(role=role, module=module, level=level)
            diff[module] = ["none", level]
        elif row.level != level:
            diff[module] = [row.level, level]
            row.level = level
            row.save(update_fields=["level", "updated_at"])
    if diff:
        audit.record("role.permissions_update", request=request, actor=actor, obj=role, changes=diff)
    from apps.accounts.selectors import permission_matrix

    return permission_matrix(role)


# --------------------------------------------------------------------------- invite codes
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


def _new_code() -> str:
    part = lambda: "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))  # noqa: E731
    return f"CW-{part()}-{part()}"


@transaction.atomic
def create_invite_code(
    *, actor: User, max_uses: int, expires_at, role_code: str | None, code: str | None, request=None
) -> InviteCode:
    role = None
    if role_code:
        role = Role.objects.filter(code=role_code).first()
        if role is None:
            raise ServiceError("role_not_found", "Unknown role.", 400)
    code = (code or "").strip().upper() or _new_code()
    if InviteCode.all_objects.filter(code=code).exists():
        raise ServiceError("code_exists", "This code already exists.", 400)
    invite = InviteCode.objects.create(
        branch=actor.branch, code=code, role=role, max_uses=max_uses, expires_at=expires_at, created_by=actor
    )
    audit.record(
        "invite_code.create",
        request=request,
        actor=actor,
        obj=invite,
        changes={"max_uses": max_uses, "expires_at": expires_at.isoformat() if expires_at else None},
    )
    return invite


@transaction.atomic
def update_invite_code(
    *, actor: User, invite: InviteCode, active=None, max_uses=None, expires_at=..., request=None
) -> InviteCode:
    changes = {}
    if active is not None and active != invite.active:
        changes["active"] = [invite.active, active]
        invite.active = active
    if max_uses is not None and max_uses != invite.max_uses:
        if max_uses < invite.used_count:
            raise ServiceError(
                "max_uses_too_low", "Max uses cannot be lower than the times it was already used.", 400
            )
        changes["max_uses"] = [invite.max_uses, max_uses]
        invite.max_uses = max_uses
    if expires_at is not ...:
        changes["expires_at"] = [
            invite.expires_at.isoformat() if invite.expires_at else None,
            expires_at.isoformat() if expires_at else None,
        ]
        invite.expires_at = expires_at
    if changes:
        invite.save()
        audit.record("invite_code.update", request=request, actor=actor, obj=invite, changes=changes)
    return invite


# --------------------------------------------------------------------------- bootstrap
@transaction.atomic
def bootstrap_admin(*, branch_code: str, branch_name: str, username: str, password: str) -> User:
    """Create the first branch and Admin. Safe to run again (it never overwrites)."""
    branch, _ = Branch.objects.get_or_create(code=branch_code, defaults={"name_en": branch_name})
    username = normalize_username(username)
    existing = User.objects.filter(username=username).first()
    if existing:
        return existing
    validate_password_policy(password, "staff", username)
    admin_role = Role.objects.get(code="admin")
    user = User.objects.create_user(
        username,
        password,
        branch=branch,
        kind="staff",
        role=admin_role,
        password_changed_at=timezone.now(),
        terms_accepted_at=timezone.now(),
        terms_version=settings.TERMS_VERSION,
    )
    StaffProfile.objects.create(branch=branch, user=user, full_name="Administrator")
    audit.record("user.bootstrap_admin", actor=user, obj=user)
    return user


def ensure_default_permissions() -> None:
    """Used by the data migration and tests: roles and the default matrix."""
    from apps.accounts.constants import DEFAULT_ROLES

    for code, name_en, name_km in DEFAULT_ROLES:
        role, _ = Role.objects.get_or_create(
            code=code, defaults={"name_en": name_en, "name_km": name_km, "is_system": True}
        )
        for module, level in DEFAULT_PERMISSIONS[code].items():
            RolePermission.objects.get_or_create(role=role, module=module, defaults={"level": level})


__all__ = ["REQUESTABLE_ROLES"]
