from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import InviteCode, StaffRequest, User
from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db
URL = "/api/v1/auth/staff/request-access/"


def test_request_creates_pending_request_and_cannot_sign_in(api, invite, signup_payload, login):
    res = api.post(URL, signup_payload)
    assert res.status_code == 201
    assert res.json()["status"] == "pending"
    req = StaffRequest.objects.get(username="chenda.lim")
    assert req.status == "pending" and req.requested_role.code == "nurse"
    assert req.password_hash != signup_payload["password"]  # stored hashed
    assert req.terms_accepted_at and req.terms_version
    assert not User.objects.filter(username="chenda.lim").exists()
    assert login("chenda.lim", signup_payload["password"]).status_code == 401
    invite.refresh_from_db()
    assert invite.used_count == 1
    assert AuditLog.objects.filter(action="staff_request.create").exists()


def test_admin_can_never_be_requested(api, invite, signup_payload):
    res = api.post(URL, {**signup_payload, "requested_role": "admin"})
    assert res.status_code == 400
    assert "requested_role" in res.json()["error"]["details"]


@pytest.mark.parametrize(
    "mutation, field",
    [
        ({"accept_terms": False}, "accept_terms"),
        ({"username": "ab"}, "username"),
        ({"username": "Has Space"}, "username"),
        ({"password": "short"}, "password"),
        ({"password": "alllowercase1!"}, "password"),
        ({"password": "NoSymbol123"}, "password"),
        ({"email": "not-an-email"}, "email"),
    ],
)
def test_invalid_sign_up_fields(api, invite, signup_payload, mutation, field):
    res = api.post(URL, {**signup_payload, **mutation})
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "validation_error"
    assert field in res.json()["error"]["details"]


def test_email_and_phone_are_optional(api, invite, signup_payload):
    assert api.post(URL, signup_payload).status_code == 201
    req = StaffRequest.objects.get()
    assert req.email is None and req.phone is None


def test_invalid_invite_codes_are_refused_the_same_way(api, invite, signup_payload):
    InviteCode.objects.create(
        branch=invite.branch, code="CW-OLD-0001", max_uses=1, expires_at=timezone.now() - timedelta(days=1)
    )
    InviteCode.objects.create(branch=invite.branch, code="CW-OFF-0001", max_uses=1, active=False)
    InviteCode.objects.create(branch=invite.branch, code="CW-FULL-001", max_uses=1, used_count=1)
    for code in ["nope", "CW-OLD-0001", "CW-OFF-0001", "CW-FULL-001"]:
        res = api.post(URL, {**signup_payload, "invite_code": code})
        assert res.status_code == 400, code
        assert res.json()["error"]["code"] == "invite_invalid", code
    assert StaffRequest.objects.count() == 0


def test_invite_code_use_limit(api, invite, signup_payload):
    for i in range(3):
        res = api.post(URL, {**signup_payload, "username": f"person.{i}x"})
        assert res.status_code == 201
    res = api.post(URL, {**signup_payload, "username": "person.four"})
    assert res.status_code == 400
    invite.refresh_from_db()
    assert invite.used_count == 3


def test_username_taken_by_user_or_pending_request(api, invite, signup_payload, make_user):
    make_user("chenda.lim")
    assert api.post(URL, signup_payload).status_code == 400
    assert api.post(URL, {**signup_payload, "username": "new.person"}).status_code == 201
    dup = api.post(URL, {**signup_payload, "username": "NEW.person"})
    assert dup.status_code == 400
    assert dup.json()["error"]["code"] == "username_taken"


def test_admin_approves_and_person_can_sign_in(admin_api, api, invite, signup_payload, login):
    api.post(URL, signup_payload)
    req = StaffRequest.objects.get()
    listed = admin_api.get("/api/v1/staff-requests/?status=pending").json()
    assert listed["count"] == 1 and listed["results"][0]["username"] == "chenda.lim"

    res = admin_api.post(f"/api/v1/staff-requests/{req.id}/approve/", {})
    assert res.status_code == 200
    assert res.json()["status"] == "approved" and res.json()["approved_role"] == "nurse"

    user = User.objects.get(username="chenda.lim")
    assert user.role.code == "nurse" and user.kind == "staff"
    assert user.staff_profile.full_name == "Chenda Lim"
    assert login("chenda.lim", signup_payload["password"]).status_code == 200  # own password
    assert AuditLog.objects.filter(action="staff_request.approve").exists()


def test_admin_can_change_the_role_when_approving(admin_api, api, invite, signup_payload):
    api.post(URL, signup_payload)
    req = StaffRequest.objects.get()
    res = admin_api.post(f"/api/v1/staff-requests/{req.id}/approve/", {"role": "doctor"})
    assert res.json()["approved_role"] == "doctor"
    assert User.objects.get(username="chenda.lim").role.code == "doctor"


def test_request_cannot_be_reviewed_twice(admin_api, api, invite, signup_payload):
    api.post(URL, signup_payload)
    req = StaffRequest.objects.get()
    assert admin_api.post(f"/api/v1/staff-requests/{req.id}/approve/", {}).status_code == 200
    again = admin_api.post(f"/api/v1/staff-requests/{req.id}/reject/", {})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_reviewed"


def test_reject_keeps_person_out(admin_api, api, invite, signup_payload, login):
    api.post(URL, signup_payload)
    req = StaffRequest.objects.get()
    res = admin_api.post(f"/api/v1/staff-requests/{req.id}/reject/", {"reason": "Not hired"})
    assert res.status_code == 200 and res.json()["status"] == "rejected"
    assert not User.objects.filter(username="chenda.lim").exists()
    assert login("chenda.lim", signup_payload["password"]).status_code == 401


def test_only_settings_editors_can_review(api, invite, signup_payload, make_user, login):
    api.post(URL, signup_payload)
    req = StaffRequest.objects.get()
    make_user("front.desk", role="front_desk")
    login("front.desk")
    assert api.get("/api/v1/staff-requests/").status_code == 403
    assert api.post(f"/api/v1/staff-requests/{req.id}/approve/", {}).status_code == 403
