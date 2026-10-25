from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from apps.accounts import services
from apps.accounts.models import InviteCode, Role, StaffRequest, User
from apps.accounts.serializers import (
    ApproveSerializer,
    ChangePasswordSerializer,
    InviteCodeCreateSerializer,
    InviteCodeSerializer,
    InviteCodeUpdateSerializer,
    LoginSerializer,
    LogoutSerializer,
    MeSerializer,
    RefreshSerializer,
    RejectSerializer,
    RolePermissionsSerializer,
    RoleSerializer,
    StaffRequestCreateSerializer,
    StaffRequestSerializer,
    UserListSerializer,
    UserUpdateSerializer,
)
from apps.core.permissions import module_permission

SettingsAccess = module_permission("settings")  # view for GET, edit for changes


class LoginThrottle(AnonRateThrottle):
    scope = "login"


class SignupThrottle(AnonRateThrottle):
    scope = "signup"


# --------------------------------------------------------------------------- auth
class LoginView(APIView):
    """Username + password sign-in for staff and patients."""

    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [LoginThrottle]

    @extend_schema(request=LoginSerializer, responses={200: dict})
    def post(self, request):
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user, tokens = services.login(request=request, **data.validated_data)
        return Response({**tokens, "user": MeSerializer(user).data})


class RefreshView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [LoginThrottle]

    @extend_schema(request=RefreshSerializer, responses={200: dict})
    def post(self, request):
        data = RefreshSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            services.refresh_tokens(refresh_token=data.validated_data["refresh"], request=request)
        )


class LogoutView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(request=LogoutSerializer, responses={204: None})
    def post(self, request):
        data = LogoutSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.logout(refresh_token=data.validated_data.get("refresh"), request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(generics.RetrieveUpdateAPIView):
    """Who am I, what is my role and what can I open. `locale` can be changed."""

    serializer_class = MeSerializer
    allow_when_password_change_required = True
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user


class ChangePasswordView(APIView):
    allow_when_password_change_required = True

    @extend_schema(request=ChangePasswordSerializer, responses={200: dict})
    def post(self, request):
        data = ChangePasswordSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        tokens = services.change_password(
            user=request.user,
            old_password=data.validated_data["old_password"],
            new_password=data.validated_data["new_password"],
            request=request,
        )
        return Response(tokens)


# --------------------------------------------------------------------------- staff sign-up
class StaffRequestAccessView(APIView):
    """Staff ask for access with an invite code. An Admin approves before anyone can sign in."""

    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [SignupThrottle]

    @extend_schema(request=StaffRequestCreateSerializer, responses={201: dict})
    def post(self, request):
        data = StaffRequestCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        req = services.create_staff_request(data=data.validated_data, request=request)
        return Response(
            {"id": req.id, "username": req.username, "status": req.status}, status=status.HTTP_201_CREATED
        )


class StaffRequestListView(generics.ListAPIView):
    serializer_class = StaffRequestSerializer
    permission_classes = [SettingsAccess]

    def get_queryset(self):
        qs = StaffRequest.objects.select_related(
            "requested_role", "approved_role", "reviewed_by", "invite_code"
        ).order_by("-created_at")
        wanted = self.request.query_params.get("status")
        return qs.filter(status=wanted) if wanted else qs


class StaffRequestApproveView(APIView):
    permission_classes = [SettingsAccess]

    @extend_schema(request=ApproveSerializer, responses={200: StaffRequestSerializer})
    def post(self, request, pk):
        data = ApproveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        req = services.approve_staff_request(
            actor=request.user,
            request_id=pk,
            role_code=data.validated_data.get("role") or None,
            request=request,
        )
        return Response(StaffRequestSerializer(req).data)


class StaffRequestRejectView(APIView):
    permission_classes = [SettingsAccess]

    @extend_schema(request=RejectSerializer, responses={200: StaffRequestSerializer})
    def post(self, request, pk):
        data = RejectSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        req = services.reject_staff_request(
            actor=request.user,
            request_id=pk,
            reason=data.validated_data.get("reason") or None,
            request=request,
        )
        return Response(StaffRequestSerializer(req).data)


# --------------------------------------------------------------------------- users and roles
class UserListView(generics.ListAPIView):
    serializer_class = UserListSerializer
    permission_classes = [SettingsAccess]

    def get_queryset(self):
        qs = User.objects.select_related("role", "staff_profile").order_by("username")
        p = self.request.query_params
        if p.get("kind"):
            qs = qs.filter(kind=p["kind"])
        if p.get("role"):
            qs = qs.filter(role__code=p["role"])
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        if p.get("q"):
            qs = qs.filter(username__icontains=p["q"].strip().lower())
        return qs


def _get_user_or_404(pk) -> User:
    user = User.objects.select_related("role").filter(pk=pk).first()
    if user is None:
        raise NotFound("User not found.")
    return user


class UserDetailView(APIView):
    permission_classes = [SettingsAccess]

    @extend_schema(responses={200: UserListSerializer})
    def get(self, request, pk):
        return Response(UserListSerializer(_get_user_or_404(pk)).data)

    @extend_schema(request=UserUpdateSerializer, responses={200: UserListSerializer})
    def patch(self, request, pk):
        data = UserUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = services.update_user(
            actor=request.user,
            target=_get_user_or_404(pk),
            role_code=data.validated_data.get("role"),
            status=data.validated_data.get("status"),
            request=request,
        )
        return Response(UserListSerializer(user).data)


class UserResetPasswordView(APIView):
    """Admin sets a temporary password. It is shown once and must be changed at next sign-in."""

    permission_classes = [SettingsAccess]

    @extend_schema(request=None, responses={200: dict})
    def post(self, request, pk):
        target = _get_user_or_404(pk)
        temp = services.reset_password(actor=request.user, target=target, request=request)
        return Response({"temporary_password": temp, "must_change_password": True})


class RoleListView(generics.ListAPIView):
    serializer_class = RoleSerializer
    permission_classes = [SettingsAccess]
    pagination_class = None
    queryset = Role.objects.order_by("name_en")


class RolePermissionsView(APIView):
    permission_classes = [SettingsAccess]

    def _role(self, code):
        role = Role.objects.filter(code=code).first()
        if role is None:
            raise NotFound("Role not found.")
        return role

    @extend_schema(responses={200: RoleSerializer})
    def get(self, request, code):
        return Response(RoleSerializer(self._role(code)).data)

    @extend_schema(request=RolePermissionsSerializer, responses={200: RoleSerializer})
    def put(self, request, code):
        role = self._role(code)
        data = RolePermissionsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.set_role_permissions(
            actor=request.user, role=role, matrix=data.validated_data, request=request
        )
        return Response(RoleSerializer(role).data)


# --------------------------------------------------------------------------- invite codes
class InviteCodeListCreateView(generics.ListAPIView):
    serializer_class = InviteCodeSerializer
    permission_classes = [SettingsAccess]
    queryset = InviteCode.objects.select_related("role").order_by("-created_at")

    @extend_schema(request=InviteCodeCreateSerializer, responses={201: InviteCodeSerializer})
    def post(self, request):
        data = InviteCodeCreateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        invite = services.create_invite_code(
            actor=request.user,
            max_uses=v["max_uses"],
            expires_at=v.get("expires_at"),
            role_code=v.get("role") or None,
            code=v.get("code"),
            request=request,
        )
        return Response(InviteCodeSerializer(invite).data, status=status.HTTP_201_CREATED)


class InviteCodeDetailView(APIView):
    permission_classes = [SettingsAccess]

    @extend_schema(request=InviteCodeUpdateSerializer, responses={200: InviteCodeSerializer})
    def patch(self, request, pk):
        invite = InviteCode.objects.select_related("role").filter(pk=pk).first()
        if invite is None:
            raise NotFound("Invite code not found.")
        data = InviteCodeUpdateSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        invite = services.update_invite_code(
            actor=request.user,
            invite=invite,
            active=v.get("active"),
            max_uses=v.get("max_uses"),
            expires_at=v["expires_at"] if "expires_at" in v else ...,
            request=request,
        )
        return Response(InviteCodeSerializer(invite).data)


__all__ = ["timezone"]
