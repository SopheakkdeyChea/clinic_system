from datetime import timedelta

import jwt
import pytest
from django.conf import settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuthSession, User
from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db
STRONG = "Str0ng!Pass"


def test_login_returns_tokens_and_profile(make_user, login):
    make_user("front.desk", role="front_desk")
    res = login("front.desk")
    assert res.status_code == 200
    body = res.json()
    assert body["access"] and body["refresh"]
    assert body["user"]["role"] == "front_desk"
    assert body["user"]["permissions"]["billing"] == "view"
    assert AuthSession.objects.filter(user__username="front.desk").count() == 1


def test_username_is_case_insensitive(make_user, login):
    make_user("front.desk")
    assert login("  Front.Desk ").status_code == 200


def test_wrong_password_and_unknown_user_look_the_same(make_user, login):
    make_user("front.desk")
    a = login("front.desk", "wrong-Pass1!")
    b = login("nobody.here", "wrong-Pass1!")
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["code"] == b.json()["error"]["code"] == "invalid_credentials"
    assert a.json()["error"]["message"] == b.json()["error"]["message"]


def test_account_locks_after_too_many_failures(make_user, login):
    make_user("front.desk")
    for _ in range(settings.LOGIN_MAX_FAILED_ATTEMPTS):
        assert login("front.desk", "wrong-Pass1!").status_code == 401
    res = login("front.desk", STRONG)  # even the right password is refused while locked
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "account_locked"
    user = User.objects.get(username="front.desk")
    user.locked_until = timezone.now() - timedelta(minutes=1)
    user.save(update_fields=["locked_until"])
    assert login("front.desk", STRONG).status_code == 200


def test_successful_login_resets_failed_count(make_user, login):
    user = make_user("front.desk")
    login("front.desk", "wrong-Pass1!")
    user.refresh_from_db()
    assert user.failed_login_count == 1
    login("front.desk", STRONG)
    user.refresh_from_db()
    assert user.failed_login_count == 0


@pytest.mark.parametrize("status_value", ["suspended", "disabled"])
def test_inactive_accounts_cannot_sign_in(make_user, login, status_value):
    make_user("front.desk", status=status_value)
    res = login("front.desk")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "account_disabled"


def test_gate_rule_needs_a_token(api):
    assert api.get("/api/v1/auth/me/").status_code == 401
    assert api.get("/api/v1/users/").status_code == 401
    assert api.get("/api/v1/audit/").status_code == 401


def test_me_works_with_token(make_user, login, api):
    make_user("front.desk")
    login("front.desk")
    res = api.get("/api/v1/auth/me/")
    assert res.status_code == 200
    assert res.json()["username"] == "front.desk"
    assert res.json()["full_name"] == "Front.Desk"


def test_refresh_rotates_and_old_token_is_dead(make_user, login, api):
    make_user("front.desk")
    first = login("front.desk").json()
    second = api.post("/api/v1/auth/refresh/", {"refresh": first["refresh"]})
    assert second.status_code == 200
    assert second.json()["refresh"] != first["refresh"]
    # reusing the old refresh token is treated as theft: every session ends
    reuse = api.post("/api/v1/auth/refresh/", {"refresh": first["refresh"]})
    assert reuse.status_code == 401
    assert reuse.json()["error"]["code"] == "token_reused"
    after = api.post("/api/v1/auth/refresh/", {"refresh": second.json()["refresh"]})
    assert after.status_code == 401
    assert AuditLog.objects.filter(action="auth.refresh_reuse_detected").exists()


def test_logout_revokes_refresh_token(make_user, login, api):
    make_user("front.desk")
    tokens = login("front.desk").json()
    assert api.post("/api/v1/auth/logout/", {"refresh": tokens["refresh"]}).status_code == 204
    res = api.post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]})
    assert res.status_code == 401
    # logging out twice, or with junk, is harmless
    assert api.post("/api/v1/auth/logout/", {"refresh": tokens["refresh"]}).status_code == 204
    assert api.post("/api/v1/auth/logout/", {"refresh": "junk"}).status_code == 204


def test_refresh_rejects_garbage(api):
    res = api.post("/api/v1/auth/refresh/", {"refresh": "not-a-token"})
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "token_invalid"


def _exp(token):
    return jwt.decode(token, options={"verify_signature": False})["exp"]


def test_remember_me_gives_longer_refresh_lifetime(make_user, login):
    make_user("front.desk")
    short = login("front.desk", remember=False).json()
    long_ = login("front.desk", remember=True, client=APIClient()).json()
    gap_days = (_exp(long_["refresh"]) - _exp(short["refresh"])) / 86400
    assert 6.5 < gap_days < 7.5  # 14 days vs 7 days for staff
    assert AuthSession.objects.filter(remember=True).count() == 1


def test_staff_access_token_is_short_and_carries_kind(make_user, login):
    make_user("front.desk")
    tokens = login("front.desk").json()
    claims = jwt.decode(tokens["access"], options={"verify_signature": False})
    assert claims["kind"] == "staff"
    assert 14 * 60 < claims["exp"] - claims["iat"] <= 15 * 60 + 5


def test_patient_account_uses_the_same_login_and_longer_lifetimes(make_user, login):
    make_user("dara_90", kind="patient")
    tokens = login("dara_90").json()
    access = jwt.decode(tokens["access"], options={"verify_signature": False})
    assert access["kind"] == "patient"
    assert 29 * 60 < access["exp"] - access["iat"] <= 30 * 60 + 5
    me = APIClient()
    me.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    res = me.get("/api/v1/auth/me/")
    assert res.json()["role"] is None
    # patients never reach staff endpoints
    assert me.get("/api/v1/users/").status_code == 403


def test_login_events_are_audited(make_user, login):
    make_user("front.desk")
    login("front.desk", "wrong-Pass1!")
    login("front.desk")
    actions = list(AuditLog.objects.values_list("action", flat=True))
    assert "auth.login_failed" in actions and "auth.login" in actions
    # no secrets in the audit log
    assert STRONG not in str(list(AuditLog.objects.values_list("changes", flat=True)))
