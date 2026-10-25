import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_health_is_open_and_checks_the_database():
    res = APIClient().get("/health/")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "up"}


def test_errors_use_one_format():
    res = APIClient().get("/api/v1/auth/me/")
    assert res.status_code == 401
    body = res.json()
    assert set(body) == {"error"} and {"code", "message"} <= set(body["error"])


def test_openapi_schema_builds():
    res = APIClient().get("/api/schema/")
    assert res.status_code == 200
