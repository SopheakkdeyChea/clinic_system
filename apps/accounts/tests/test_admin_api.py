import pytest

from apps.accounts.models import InviteCode, RolePermission, User
from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db
STRONG = "Str0ng!Pass"


# ------------------------------------------------------------------ permissions are data
def test_default_matrix_matches_the_settings_screen(admin_api):
    res = admin_api.get("/api/v1/roles/")
    assert res.status_code == 200
    roles = {r["code"]: r["permissions"] for r in res.json()}
    assert set(roles) == {"front_desk", "nurse", "doctor", "pharmacist", "cashier", "admin"}
    assert roles["doctor"]["consult_notes"] == "edit"
    assert roles["front_desk"]["consult_notes"] == "none"
    assert roles["cashier"]["billing"] == "edit"
    assert all(level == "edit" for level in roles["admin"].values())


def test_front_desk_cannot_open_settings(make_user, login, api):
    make_user("front.desk", role="front_desk")
    login("front.desk")
    for url in ["/api/v1/users/", "/api/v1/roles/", "/api/v1/invite-codes/", "/api/v1/audit/"]:
        assert api.get(url).status_code == 403, url


def test_changing_a_cell_changes_access_without_a_release(admin_api, make_user, login):
    make_user("front.desk", role="front_desk")
    from rest_framework.test import APIClient

    desk = APIClient()
    login("front.desk", client=desk)
    assert desk.get("/api/v1/roles/").status_code == 403
    res = admin_api.put("/api/v1/roles/front_desk/permissions/", {"settings": "view"})
    assert res.status_code == 200 and res.json()["permissions"]["settings"] == "view"
    assert desk.get("/api/v1/roles/").status_code == 200  # view lets them read...
    assert (
        desk.put("/api/v1/roles/doctor/permissions/", {"billing": "none"}).status_code == 403
    )  # ...but not change anything
    assert AuditLog.objects.filter(action="role.permissions_update").exists()


def test_permission_updates_are_validated(admin_api):
    assert admin_api.put("/api/v1/roles/doctor/permissions/", {"nope": "view"}).status_code == 400
    assert admin_api.put("/api/v1/roles/doctor/permissions/", {"billing": "all"}).status_code == 400
    assert admin_api.put("/api/v1/roles/doctor/permissions/", {}).status_code == 400
    assert admin_api.put("/api/v1/roles/ghost/permissions/", {"billing": "view"}).status_code == 404


def test_admin_cannot_lock_itself_out_of_settings(admin_api):
    res = admin_api.put("/api/v1/roles/admin/permissions/", {"settings": "view"})
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "admin_lockout"
    assert RolePermission.objects.get(role__code="admin", module="settings").level == "edit"


# ------------------------------------------------------------------ users
def test_list_and_filter_users(admin_api, make_user):
    make_user("nurse.one", role="nurse")
    make_user("doctor.one", role="doctor")
    res = admin_api.get("/api/v1/users/?role=nurse")
    assert [u["username"] for u in res.json()["results"]] == ["nurse.one"]
    assert admin_api.get("/api/v1/users/?q=DOCTOR").json()["count"] == 1


def test_change_role_and_suspend(admin_api, make_user, login, api):
    target = make_user("nurse.one", role="nurse")
    res = admin_api.patch(f"/api/v1/users/{target.id}/", {"role": "doctor"})
    assert res.status_code == 200 and res.json()["role"] == "doctor"
    res = admin_api.patch(f"/api/v1/users/{target.id}/", {"status": "suspended"})
    assert res.json()["status"] == "suspended"
    assert login("nurse.one").status_code == 403
    assert AuditLog.objects.filter(action="user.update").count() == 2


def test_suspending_ends_existing_sessions(admin_api, make_user, login):
    from rest_framework.test import APIClient

    target = make_user("nurse.one", role="nurse")
    nurse = APIClient()
    tokens = login("nurse.one", client=nurse).json()
    admin_api.patch(f"/api/v1/users/{target.id}/", {"status": "disabled"})
    res = nurse.post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]})
    assert res.status_code == 401
    assert nurse.get("/api/v1/auth/me/").status_code == 401  # access token refused too


def test_cannot_change_own_role_or_status(admin_api, admin):
    res = admin_api.patch(f"/api/v1/users/{admin.id}/", {"status": "disabled"})
    assert res.status_code == 400 and res.json()["error"]["code"] == "cannot_modify_self"


def test_last_admin_guard_blocks_removing_the_only_admin(admin_api, make_user):
    # Two admins; disable one, then try to demote the other through a third actor -> guard.
    second = make_user("admin.two", role="admin")
    assert admin_api.patch(f"/api/v1/users/{second.id}/", {"status": "disabled"}).status_code == 200
    only_admin = User.objects.get(username="admin.user")
    # an editor with settings=edit who is not an admin tries to disable the last admin
    from apps.accounts.models import RolePermission

    make_user("manager.one", role="cashier")
    RolePermission.objects.filter(role__code="cashier", module="settings").update(level="edit")
    from rest_framework.test import APIClient

    c = APIClient()
    res = c.post("/api/v1/auth/login/", {"username": "manager.one", "password": "Str0ng!Pass"})
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {res.json()['access']}")
    res = c.patch(f"/api/v1/users/{only_admin.id}/", {"status": "suspended"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "last_admin"


# ------------------------------------------------------------------ passwords
def test_reset_password_forces_change_before_anything_else(admin_api, make_user, login):
    from rest_framework.test import APIClient

    target = make_user("nurse.one", role="nurse")
    res = admin_api.post(f"/api/v1/users/{target.id}/reset-password/")
    assert res.status_code == 200
    temp = res.json()["temporary_password"]
    assert len(temp) >= 12

    nurse = APIClient()
    first = login("nurse.one", temp, client=nurse)
    assert first.status_code == 200
    assert first.json()["user"]["must_change_password"] is True
    # every other endpoint is blocked until the password is changed
    blocked = nurse.get("/api/v1/roles/")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "password_change_required"
    assert nurse.get("/api/v1/auth/me/").status_code == 200  # allowed

    weak = nurse.post("/api/v1/auth/password/change/", {"old_password": temp, "new_password": "weak"})
    assert weak.status_code == 400
    ok = nurse.post(
        "/api/v1/auth/password/change/", {"old_password": temp, "new_password": "Brand-New-Pass1"}
    )
    assert ok.status_code == 200 and ok.json()["access"]
    target.refresh_from_db()
    assert target.must_change_password is False
    assert login("nurse.one", "Brand-New-Pass1", client=APIClient()).status_code == 200
    assert login("nurse.one", temp, client=APIClient()).status_code == 401
    assert "temporary_password" not in str(list(AuditLog.objects.values_list("changes", flat=True)))


def test_change_password_needs_the_old_one(make_user, login, api):
    make_user("front.desk")
    login("front.desk")
    res = api.post(
        "/api/v1/auth/password/change/", {"old_password": "wrong-Pass1!", "new_password": "Another-Pass1!"}
    )
    assert res.status_code == 400


def test_change_password_revokes_other_sessions(make_user, login, api):
    from rest_framework.test import APIClient

    make_user("front.desk")
    other = APIClient()
    old_tokens = login("front.desk", client=other).json()
    login("front.desk")
    res = api.post(
        "/api/v1/auth/password/change/", {"old_password": STRONG, "new_password": "Another-Pass1!"}
    )
    assert res.status_code == 200
    stale = other.post("/api/v1/auth/refresh/", {"refresh": old_tokens["refresh"]})
    assert stale.status_code == 401


def test_cannot_reset_own_password_through_admin_endpoint(admin_api, admin):
    assert admin_api.post(f"/api/v1/users/{admin.id}/reset-password/").status_code == 400


# ------------------------------------------------------------------ invite codes
def test_invite_code_lifecycle(admin_api):
    res = admin_api.post("/api/v1/invite-codes/", {"max_uses": 5})
    assert res.status_code == 201
    code = res.json()
    assert code["code"].startswith("CW-") and code["max_uses"] == 5 and code["active"]
    assert admin_api.get("/api/v1/invite-codes/").json()["count"] == 1

    res = admin_api.patch(f"/api/v1/invite-codes/{code['id']}/", {"active": False})
    assert res.json()["active"] is False

    InviteCode.objects.filter(pk=code["id"]).update(used_count=3)
    res = admin_api.patch(f"/api/v1/invite-codes/{code['id']}/", {"max_uses": 2})
    assert res.status_code == 400 and res.json()["error"]["code"] == "max_uses_too_low"


def test_custom_invite_code_must_be_unique(admin_api):
    assert admin_api.post("/api/v1/invite-codes/", {"code": "spring-2026"}).status_code == 201
    dup = admin_api.post("/api/v1/invite-codes/", {"code": "SPRING-2026"})
    assert dup.status_code == 400 and dup.json()["error"]["code"] == "code_exists"
