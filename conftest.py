import pytest
from rest_framework.test import APIClient

from apps.accounts.models import InviteCode, StaffProfile, User
from apps.core.models import Branch

STRONG = "Str0ng!Pass"


@pytest.fixture
def branch(db):
    return Branch.objects.create(code="PP1", name_en="CareWell Clinic")


@pytest.fixture
def make_user(branch):
    def _make(username="staff.one", role="front_desk", password=STRONG, kind="staff", **extra):
        from apps.accounts.models import Role

        role_obj = Role.objects.get(code=role) if kind == "staff" else None
        user = User.objects.create_user(username, password, branch=branch, kind=kind, role=role_obj, **extra)
        if kind == "staff":
            StaffProfile.objects.create(branch=branch, user=user, full_name=username.title())
        return user

    return _make


@pytest.fixture
def admin(make_user):
    return make_user("admin.user", role="admin")


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def login(api):
    """login(username, password) -> response json. Also sets the Authorization header."""

    def _login(username, password=STRONG, remember=False, client=None):
        c = client or api
        res = c.post(
            "/api/v1/auth/login/", {"username": username, "password": password, "remember": remember}
        )
        if res.status_code == 200:
            c.credentials(HTTP_AUTHORIZATION=f"Bearer {res.json()['access']}")
        return res

    return _login


@pytest.fixture
def admin_api(admin, login):
    c = APIClient()
    assert login("admin.user", client=c).status_code == 200
    return c


@pytest.fixture
def invite(branch, admin):
    return InviteCode.objects.create(branch=branch, code="CW-TEST-0001", max_uses=3, created_by=admin)


@pytest.fixture
def signup_payload():
    return {
        "full_name": "Chenda Lim",
        "username": "chenda.lim",
        "password": STRONG,
        "requested_role": "nurse",
        "invite_code": "CW-TEST-0001",
        "accept_terms": True,
    }
