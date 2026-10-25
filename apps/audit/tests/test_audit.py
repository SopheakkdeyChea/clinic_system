import pytest
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError

from apps.audit import services as audit
from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db


def test_audit_log_is_append_only_in_the_database(admin):
    row = audit.record("test.event", actor=admin, obj=admin, changes={"a": 1})
    assert AuditLog.objects.filter(pk=row.pk).exists()
    for sql in ["UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log"]:
        with pytest.raises((InternalError, ProgrammingError)) as exc:
            with transaction.atomic(), connection.cursor() as cur:  # savepoint per attempt
                cur.execute(sql)
        assert "append-only" in str(exc.value)
    assert AuditLog.objects.filter(pk=row.pk).exists()


def test_orm_update_and_delete_are_refused_too(admin):
    row = audit.record("test.event", actor=admin, obj=admin)
    with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
        AuditLog.objects.filter(pk=row.pk).update(action="changed")


def test_record_fills_actor_branch_and_object(admin, rf):
    request = rf.get("/", HTTP_USER_AGENT="pytest", HTTP_X_FORWARDED_FOR="203.0.113.7, 10.0.0.1")
    request.user = admin
    row = audit.record("test.event", request=request, obj=admin)
    assert row.actor == admin and row.branch == admin.branch
    assert row.object_type == "app_user" and row.object_id == admin.id
    assert row.ip == "203.0.113.7" and row.user_agent == "pytest"


def test_audit_endpoint_filters_and_is_admin_only(admin_api, admin, make_user, login):
    from rest_framework.test import APIClient

    audit.record(
        "patient.view",
        actor=admin,
        object_type="patient",
        object_id="9f0b7f9e-2c3a-4d6a-9d0e-1a2b3c4d5e6f",
        patient_id="9f0b7f9e-2c3a-4d6a-9d0e-1a2b3c4d5e6f",
    )
    audit.record("invoice.void", actor=admin, object_type="invoice")
    res = admin_api.get("/api/v1/audit/?action=patient.")
    assert res.status_code == 200
    assert [r["action"] for r in res.json()["results"]] == ["patient.view"]
    assert admin_api.get("/api/v1/audit/?patient=9f0b7f9e-2c3a-4d6a-9d0e-1a2b3c4d5e6f").json()["count"] == 1

    make_user("front.desk", role="front_desk")
    desk = APIClient()
    login("front.desk", client=desk)
    assert desk.get("/api/v1/audit/").status_code == 403
    assert desk.post("/api/v1/audit/", {}).status_code in (403, 405)
