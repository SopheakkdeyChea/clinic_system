from django.urls import path

from apps.accounts import views

urlpatterns = [
    # auth
    path("auth/login/", views.LoginView.as_view(), name="auth-login"),
    path("auth/refresh/", views.RefreshView.as_view(), name="auth-refresh"),
    path("auth/logout/", views.LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", views.MeView.as_view(), name="auth-me"),
    path("auth/password/change/", views.ChangePasswordView.as_view(), name="auth-password-change"),
    path(
        "auth/staff/request-access/", views.StaffRequestAccessView.as_view(), name="auth-staff-request-access"
    ),
    # staff requests (Admin)
    path("staff-requests/", views.StaffRequestListView.as_view(), name="staff-request-list"),
    path(
        "staff-requests/<uuid:pk>/approve/",
        views.StaffRequestApproveView.as_view(),
        name="staff-request-approve",
    ),
    path(
        "staff-requests/<uuid:pk>/reject/",
        views.StaffRequestRejectView.as_view(),
        name="staff-request-reject",
    ),
    # users, roles, invite codes
    path("users/", views.UserListView.as_view(), name="user-list"),
    path("users/<uuid:pk>/", views.UserDetailView.as_view(), name="user-detail"),
    path(
        "users/<uuid:pk>/reset-password/", views.UserResetPasswordView.as_view(), name="user-reset-password"
    ),
    path("roles/", views.RoleListView.as_view(), name="role-list"),
    path("roles/<str:code>/permissions/", views.RolePermissionsView.as_view(), name="role-permissions"),
    path("invite-codes/", views.InviteCodeListCreateView.as_view(), name="invite-code-list"),
    path("invite-codes/<uuid:pk>/", views.InviteCodeDetailView.as_view(), name="invite-code-detail"),
]
