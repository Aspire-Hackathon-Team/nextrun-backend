from axes.handlers.proxy import AxesProxyHandler
from django.contrib.auth import authenticate
from django.contrib.auth.signals import user_logged_in
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import exceptions, generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from apps.common.serializers import MessageSerializer

from . import services
from .models import User
from .serializers import (
    ChangeEmailSerializer,
    ChangePasswordSerializer,
    EmailSerializer,
    LoginResponseSerializer,
    LoginSerializer,
    RefreshSerializer,
    RegisterSerializer,
    ResetPasswordSerializer,
    TokenPairSerializer,
    TokenSerializer,
    UserSerializer,
    check_password_rules,
)


class LockedOut(exceptions.Throttled):
    default_code = "rate_limited"


def validated(serializer_class, request) -> dict:
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class PublicView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get_authenticate_header(self, request):
        # Without this header DRF would turn "wrong password" from 401 into 403.
        return "Bearer"


@extend_schema(tags=["Accounts"])
class RegisterView(PublicView):
    throttle_scope = "register"

    @extend_schema(
        summary="Create an account",
        description="The reply is the same when the email is already registered.",
        request=RegisterSerializer,
        responses={201: MessageSerializer},
    )
    def post(self, request):
        services.register(**validated(RegisterSerializer, request))
        return Response(
            {"message": "Please check your email to confirm your address, then sign in."},
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["Accounts"])
class LoginView(PublicView):
    throttle_scope = "login"

    @extend_schema(summary="Sign in", request=LoginSerializer, responses=LoginResponseSerializer)
    def post(self, request):
        data = validated(LoginSerializer, request)
        email = data["email"].strip().lower()
        django_request = request._request
        if not AxesProxyHandler.is_allowed(django_request, {"username": email}):
            raise LockedOut(wait=15 * 60)
        user = authenticate(django_request, username=email, password=data["password"])
        if user is None:
            raise exceptions.AuthenticationFailed(
                "Email or password is incorrect.", code="invalid_credentials"
            )
        # Updates last_login and clears the failed-attempt counter.
        user_logged_in.send(sender=User, request=django_request, user=user)
        return Response({**services.issue_tokens(user), "user": UserSerializer(user).data})


@extend_schema(tags=["Accounts"])
class RefreshView(PublicView):
    @extend_schema(
        summary="Get new tokens",
        description="Each refresh token works once. Store the new one from the reply.",
        request=RefreshSerializer,
        responses=TokenPairSerializer,
    )
    def post(self, request):
        validated(RefreshSerializer, request)
        serializer = TokenRefreshSerializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except User.DoesNotExist as error:
            raise TokenError("User not found") from error
        return Response(serializer.validated_data)


@extend_schema(tags=["Accounts"])
class LogoutView(APIView):
    @extend_schema(summary="Sign out", request=RefreshSerializer, responses={204: None})
    def post(self, request):
        data = validated(RefreshSerializer, request)
        token = RefreshToken(data["refresh"])
        if str(token.get("user_id")) != str(request.user.pk):
            raise TokenError("Token belongs to another user")
        token.blacklist()
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Accounts"])
class VerifyEmailView(PublicView):
    @extend_schema(
        summary="Confirm an email address", request=TokenSerializer, responses=MessageSerializer
    )
    def post(self, request):
        if not services.verify_email(validated(TokenSerializer, request)["token"]):
            raise exceptions.ValidationError({"token": ["This link is invalid or has expired."]})
        return Response({"message": "Your email address is confirmed."})


@extend_schema(tags=["Accounts"])
class ResendVerificationView(APIView):
    throttle_scope = "email"

    @extend_schema(
        summary="Send the confirmation email again", request=None, responses=MessageSerializer
    )
    def post(self, request):
        if not request.user.email_verified_at:
            services.send_verification(request.user)
        return Response({"message": "Please check your email."})


@extend_schema(tags=["Accounts"])
class ForgotPasswordView(PublicView):
    throttle_scope = "email"

    @extend_schema(
        summary="Ask for a password reset link",
        description="Always succeeds, so it does not reveal which emails are registered.",
        request=EmailSerializer,
        responses=MessageSerializer,
    )
    def post(self, request):
        services.send_password_reset(validated(EmailSerializer, request)["email"])
        return Response({"message": "If this email is registered, a reset link is on its way."})


@extend_schema(tags=["Accounts"])
class ResetPasswordView(PublicView):
    throttle_scope = "email"

    @extend_schema(
        summary="Set a new password from a link",
        request=ResetPasswordSerializer,
        responses=MessageSerializer,
    )
    def post(self, request):
        data = validated(ResetPasswordSerializer, request)
        user = services.user_for_reset(data["uid"], data["token"])
        if user is None:
            raise exceptions.ValidationError({"token": ["This link is invalid or has expired."]})
        check_password_rules(data["new_password"], user, "new_password")
        services.set_password(user, data["new_password"])
        return Response({"message": "Your password is changed. Please sign in."})


@extend_schema(tags=["Accounts"])
class ChangePasswordView(APIView):
    throttle_scope = "login"

    @extend_schema(
        summary="Change password",
        description="Signs out every other session.",
        request=ChangePasswordSerializer,
        responses=TokenPairSerializer,
    )
    def post(self, request):
        data = validated(ChangePasswordSerializer, request)
        if not request.user.check_password(data["current_password"]):
            raise exceptions.ValidationError({"current_password": ["This is not correct."]})
        check_password_rules(data["new_password"], request.user, "new_password")
        services.set_password(request.user, data["new_password"])
        return Response(services.issue_tokens(request.user))


@extend_schema(tags=["Accounts"])
@extend_schema_view(
    get=extend_schema(summary="My profile and roles"),
    patch=extend_schema(summary="Update my profile and alert settings"),
)
class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user


@extend_schema(tags=["Accounts"])
class ChangeEmailView(APIView):
    throttle_scope = "email"

    @extend_schema(
        summary="Change email address",
        description="Takes effect after the link sent to the new address is opened.",
        request=ChangeEmailSerializer,
        responses=MessageSerializer,
    )
    def post(self, request):
        data = validated(ChangeEmailSerializer, request)
        if not request.user.check_password(data["password"]):
            raise exceptions.ValidationError({"password": ["This is not correct."]})
        services.send_verification(request.user, data["new_email"])
        return Response({"message": "Please open the link sent to your new address."})
