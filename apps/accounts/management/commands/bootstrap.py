import os
from getpass import getpass

from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import ValidationError

from apps.accounts import services


class Command(BaseCommand):
    help = (
        "Create the first branch and Admin account. Safe to run again. "
        "Values come from options, then BOOTSTRAP_* environment variables."
    )

    def add_arguments(self, parser):
        parser.add_argument("--branch-code", default=os.environ.get("BOOTSTRAP_BRANCH_CODE", "PP1"))
        parser.add_argument(
            "--branch-name", default=os.environ.get("BOOTSTRAP_BRANCH_NAME", "CareWell Clinic")
        )
        parser.add_argument("--username", default=os.environ.get("BOOTSTRAP_ADMIN_USERNAME", "admin"))
        parser.add_argument("--password", default=os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", ""))

    def handle(self, *args, **opts):
        password = opts["password"] or getpass("Admin password: ")
        try:
            user = services.bootstrap_admin(
                branch_code=opts["branch_code"],
                branch_name=opts["branch_name"],
                username=opts["username"],
                password=password,
            )
        except ValidationError as exc:
            raise CommandError(f"Password rejected: {exc.detail}") from exc
        self.stdout.write(
            self.style.SUCCESS(f"Admin '{user.username}' is ready for branch {opts['branch_code']}.")
        )
