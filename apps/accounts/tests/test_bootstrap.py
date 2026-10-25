import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import User
from apps.core.models import Branch

pytestmark = pytest.mark.django_db


def test_bootstrap_creates_branch_and_admin_who_can_sign_in(api, login):
    call_command(
        "bootstrap",
        username="First.Admin",
        password="Str0ng!Pass",
        branch_code="PP1",
        branch_name="CareWell Clinic",
    )
    user = User.objects.get(username="first.admin")
    assert user.role.code == "admin" and user.branch.code == "PP1"
    assert user.staff_profile.full_name == "Administrator"
    assert login("first.admin").status_code == 200


def test_bootstrap_is_safe_to_run_twice(db):
    for _ in range(2):
        call_command(
            "bootstrap",
            username="first.admin",
            password="Str0ng!Pass",
            branch_code="PP1",
            branch_name="CareWell Clinic",
        )
    assert User.objects.filter(username="first.admin").count() == 1
    assert Branch.objects.filter(code="PP1").count() == 1


def test_bootstrap_refuses_a_weak_password(db):
    with pytest.raises(CommandError):
        call_command(
            "bootstrap",
            username="first.admin",
            password="weak",
            branch_code="PP1",
            branch_name="CareWell Clinic",
        )
    assert not User.objects.filter(username="first.admin").exists()
