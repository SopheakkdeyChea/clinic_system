"""Permissions.

* Gate rule: IsAuthenticated is the default for every view (see settings).
* Module permissions are data, not code: `role_permission` holds one row per role and
  module with a level (none, view, edit). `module_permission("billing")` builds a DRF
  permission class that needs `view` for safe methods and `edit` for everything else.
"""

from rest_framework import exceptions, permissions

LEVELS = {"none": 0, "view": 1, "edit": 2}


class NoPendingPasswordChange(permissions.BasePermission):
    """A user with a temporary password may only change it (or sign out)."""

    code = "password_change_required"
    message = "You must change your temporary password first."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return True  # IsAuthenticated decides
        if not getattr(user, "must_change_password", False):
            return True
        if getattr(view, "allow_when_password_change_required", False):
            return True
        raise exceptions.PermissionDenied(self.message, code=self.code)


def module_permission(module: str, *, read: str = "view", write: str = "edit"):
    """Return a permission class for one module. Staff only."""

    class ModulePermission(permissions.BasePermission):
        message = "Your role does not allow this."

        def has_permission(self, request, view):
            user = request.user
            if not user or not user.is_authenticated or user.kind != "staff":
                return False
            # views that set their own permission_classes must keep the password-change gate
            NoPendingPasswordChange().has_permission(request, view)
            from apps.accounts.selectors import permission_level

            needed = read if request.method in permissions.SAFE_METHODS else write
            return LEVELS[permission_level(user, module)] >= LEVELS[needed]

    ModulePermission.__name__ = f"ModulePermission_{module}"
    return ModulePermission
