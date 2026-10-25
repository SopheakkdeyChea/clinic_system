"""Read queries for accounts."""

from apps.accounts.constants import MODULES
from apps.accounts.models import RolePermission


def permission_matrix(role) -> dict[str, str]:
    """{module: level} for a role. Missing rows count as 'none'."""
    matrix = {m: "none" for m in MODULES}
    if role is not None:
        for row in RolePermission.objects.filter(role=role):
            matrix[row.module] = row.level
    return matrix


def permission_level(user, module: str) -> str:
    """Level of a user on a module. Cached on the user object for the request."""
    cache = getattr(user, "_perm_cache", None)
    if cache is None:
        cache = permission_matrix(user.role) if user.role_id else {m: "none" for m in MODULES}
        user._perm_cache = cache
    return cache.get(module, "none")
