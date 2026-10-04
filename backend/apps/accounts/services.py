from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.core import errors
from apps.core.crypto import keyed_digest, new_token
from apps.core.events import publish

from . import selectors
from .events import PinChanged, RoleGranted
from .models import ApprovalToken, Membership, StaffPin, User
from .permissions import ALL_PERMISSIONS, Role, permissions_for_roles

PIN_MAX_FAILURES_PER_DEVICE = 10
PIN_WINDOW_SECONDS = 5 * 60


def _bump_failures(key: str, window: int) -> int:
    if cache.add(key, 1, timeout=window):
        return 1
    try:
        return int(cache.incr(key))
    except ValueError:
        cache.set(key, 1, timeout=window)
        return 1


@transaction.atomic
def create_user(*, email: str, full_name: str, password: str | None = None) -> User:
    if User.objects.filter(email__iexact=email).exists():
        raise errors.ValidationError(fields={"email": ["A user with this email already exists."]})
    return User.objects.create_user(email=email, password=password, full_name=full_name)


@transaction.atomic
def grant_role(
    *, user: User, organization: Any, role: str, location: Any = None, actor: Any = None
) -> Membership:
    if role not in Role.values:
        raise errors.ValidationError(fields={"role": ["Unknown role."]})
    if location is not None and location.organization_id != organization.id:
        raise errors.ValidationError(fields={"location": ["Location is not in this organization."]})
    membership, created = Membership.objects.get_or_create(
        user=user,
        organization=organization,
        location=location,
        role=role,
        defaults={"created_by": actor},
    )
    if created:
        publish(
            RoleGranted(
                organization_id=organization.id,
                location_id=getattr(location, "id", None),
                user_id=user.pk,
                role=role,
                actor_id=getattr(actor, "pk", None),
            )
        )
    return membership


def _validate_pin(pin: str) -> None:
    if not (pin.isdigit() and 4 <= len(pin) <= 6):
        raise errors.ValidationError(fields={"pin": ["PIN must be 4 to 6 digits."]})


@transaction.atomic
def set_pin(*, user: User, organization: Any, pin: str, actor: Any = None) -> StaffPin:
    _validate_pin(pin)
    digest = keyed_digest(f"{organization.id}:{pin}", purpose="staff-pin")
    existing = StaffPin.objects.filter(organization=organization, user=user).first()
    if existing is not None and existing.pin_digest == digest:
        return existing
    try:
        with transaction.atomic():
            staff_pin, _ = StaffPin.objects.update_or_create(
                organization=organization,
                user=user,
                defaults={"pin_digest": digest, "created_by": actor},
            )
    except IntegrityError as exc:
        raise errors.ValidationError(
            "That PIN is already used by someone else here. Choose another.",
            code="pin_taken",
            fields={"pin": ["PIN already in use."]},
        ) from exc
    publish(
        PinChanged(
            organization_id=organization.id, user_id=user.pk, actor_id=getattr(actor, "pk", None)
        )
    )
    return staff_pin


def authenticate_password(*, email: str, password: str, ip: str) -> User:
    """Email + password login with a lockout of 5 failures per 15 min per account+IP (PLT-02)."""
    key = f"login-failures:{keyed_digest(email.strip().lower(), purpose='login')}:{ip}"
    failures = cache.get(key, 0)
    if failures >= settings.ORION_LOGIN_MAX_FAILURES:
        raise errors.RateLimited(
            "Too many failed sign-in attempts. Wait 15 minutes and try again.",
            code="too_many_attempts",
        )
    user = authenticate(username=email.strip().lower(), password=password)
    if not isinstance(user, User) or not user.is_active:
        _bump_failures(key, settings.ORION_LOGIN_WINDOW_SECONDS)
        raise errors.ValidationError("Email or password is incorrect.", code="invalid_credentials")
    cache.delete(key)
    return user


def authenticate_pin(*, device: Any, pin: str) -> User:
    """PIN login on a registered device; the user must be a member at the device's location."""
    key = f"pin-failures:{device.pk}"
    if cache.get(key, 0) >= PIN_MAX_FAILURES_PER_DEVICE:
        raise errors.RateLimited(
            "Too many wrong PINs on this device. Wait 5 minutes.", code="too_many_attempts"
        )
    digest = keyed_digest(f"{device.organization_id}:{pin}", purpose="staff-pin")
    staff_pin = (
        StaffPin.objects.select_related("user")
        .filter(organization_id=device.organization_id, pin_digest=digest, user__is_active=True)
        .first()
    )
    if staff_pin is None or not selectors.is_member_at_location(staff_pin.user, device.location):
        _bump_failures(key, PIN_WINDOW_SECONDS)
        raise errors.ValidationError("Wrong PIN. Try again.", code="invalid_pin")
    cache.delete(key)
    return staff_pin.user


def request_password_reset(*, email: str) -> None:
    """Email a reset link if the account exists. Callers always respond the same way."""
    user = User.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if user is None:
        return
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = f"{settings.ORION_FRONTEND_URL}/reset-password?uid={uid}&token={token}"
    send_mail(
        subject="Reset your ORION password",
        message=f"Use this link to choose a new password:\n\n{link}\n\n"
        "If you did not ask for this, you can ignore this email.",
        from_email=None,
        recipient_list=[user.email],
    )


@transaction.atomic
def confirm_password_reset(*, uid: str, token: str, new_password: str) -> User:
    invalid = errors.ValidationError(
        "This reset link is invalid or has expired.", code="invalid_reset_link"
    )
    try:
        pk = force_str(urlsafe_base64_decode(uid))
    except (TypeError, ValueError):
        raise invalid from None
    user = User.objects.filter(pk=pk, is_active=True).first() if pk.isdigit() else None
    if user is None or not default_token_generator.check_token(user, token):
        raise invalid
    try:
        validate_password(new_password, user)
    except DjangoValidationError as exc:
        raise errors.ValidationError(fields={"new_password": list(exc.messages)}) from exc
    user.set_password(new_password)
    user.save(update_fields=["password"])
    return user


# --- Manager approvals (J-03) --------------------------------------------------------------------

APPROVAL_TTL_SECONDS = 120


@dataclass(frozen=True)
class IssuedApproval:
    token: str
    approver: User
    expires_at: Any


@transaction.atomic
def issue_approval(*, location: Any, pin: str, action: str, requested_by: Any) -> IssuedApproval:
    """A manager enters their PIN on someone else's device to approve one action.

    The approver must hold ``action`` as a permission at the location. Wrong PINs count toward a
    per-location lockout, like PIN login.
    """
    if action not in ALL_PERMISSIONS:
        raise errors.ValidationError(fields={"action": ["Unknown action."]})
    key = f"approval-failures:{location.pk}"
    if cache.get(key, 0) >= PIN_MAX_FAILURES_PER_DEVICE:
        raise errors.RateLimited("Too many wrong PINs. Wait 5 minutes.", code="too_many_attempts")
    digest = keyed_digest(f"{location.organization_id}:{pin}", purpose="staff-pin")
    staff_pin = (
        StaffPin.objects.select_related("user")
        .filter(organization_id=location.organization_id, pin_digest=digest, user__is_active=True)
        .first()
    )
    if staff_pin is None:
        _bump_failures(key, PIN_WINDOW_SECONDS)
        raise errors.ValidationError("Wrong PIN. Try again.", code="invalid_pin")
    cache.delete(key)
    approver = staff_pin.user
    roles = selectors.roles_at_location(approver, location)
    if action not in permissions_for_roles(roles):
        raise errors.PermissionDenied(
            f"{approver.full_name} cannot approve this.", code="approver_not_allowed"
        )
    token = new_token()
    expires_at = timezone.now() + timedelta(seconds=APPROVAL_TTL_SECONDS)
    ApprovalToken.objects.create(
        organization_id=location.organization_id,
        location=location,
        approver=approver,
        requested_by=requested_by if getattr(requested_by, "pk", None) else None,
        action=action,
        token_digest=keyed_digest(token, purpose="approval"),
        expires_at=expires_at,
    )
    return IssuedApproval(token=token, approver=approver, expires_at=expires_at)


def authorize(*, location: Any, actor: Any, action: str, approval_token: str | None) -> User:
    """Who authorized ``action``: the actor if they hold the permission, else the approver of a
    valid, unused approval token for this action and location (consumed here)."""
    if isinstance(actor, User) and action in permissions_for_roles(
        selectors.roles_at_location(actor, location)
    ):
        return actor
    if not approval_token:
        raise errors.PermissionDenied("A manager needs to approve this.", code="approval_required")
    approval = (
        ApprovalToken.objects.select_for_update()
        .select_related("approver")
        .filter(
            token_digest=keyed_digest(approval_token, purpose="approval"),
            location=location,
            action=action,
            used_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .first()
    )
    if approval is None:
        raise errors.PermissionDenied(
            "That approval has expired or was already used. Ask again.", code="approval_invalid"
        )
    approval.used_at = timezone.now()
    approval.save(update_fields=["used_at", "updated_at"])
    return approval.approver
