"""Password rules (checked by the API, not the database).

Patients: at least 8 characters.
Staff: at least 8 characters with upper and lower case letters, a number and a symbol,
the same rules the sign-up screens show.
"""

import re

from rest_framework import serializers

USERNAME_RE = re.compile(r"^[a-z0-9._-]{4,32}$")
MIN_LENGTH = 8


def password_problems(password: str, kind: str, username: str = "") -> list[str]:
    problems = []
    if len(password) < MIN_LENGTH:
        problems.append("Use at least 8 characters.")
    if kind == "staff":
        if not re.search(r"[a-z]", password) or not re.search(r"[A-Z]", password):
            problems.append("Use both upper and lower case letters.")
        if not re.search(r"\d", password):
            problems.append("Include a number.")
        if not re.search(r"[^A-Za-z0-9]", password):
            problems.append("Include a symbol.")
    if username and password.lower() == username.lower():
        problems.append("The password cannot be the same as the username.")
    return problems


def validate_password_policy(password: str, kind: str, username: str = "") -> str:
    problems = password_problems(password, kind, username)
    if problems:
        raise serializers.ValidationError(problems)
    return password


def normalize_username(value: str) -> str:
    return (value or "").strip().lower()


def validate_username(value: str) -> str:
    value = normalize_username(value)
    if not USERNAME_RE.match(value):
        raise serializers.ValidationError("Use 4 to 32 letters, numbers, dot, dash or underscore.")
    return value
