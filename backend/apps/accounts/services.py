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
from apps.core.crypto import decrypt_bytes, encrypt_bytes, keyed_digest, new_code, new_token
from apps.core.events import publish

from . import selectors
from .events import MfaEnrolled, MfaReset, PinChanged, RoleGranted
from .models import ApprovalToken, Membership, MfaDevice, MfaRecoveryCode, StaffPin, User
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


# --- MFA (TOTP) for owners and GMs (PLT-02 R2) ---------------------------------------------------

MFA_VERIFY = "verify"
MFA_ENROLL = "enroll"
RECOVERY_CODE_COUNT = 10


def mfa_required(user: User) -> bool:
    return selectors.holds_any_role(user, settings.MFA_REQUIRED_ROLES)


def login_mfa_state(user: User) -> str | None:
    """What a password login still owes: a code (enrolled), enrollment (role needs MFA), or
    nothing. Anyone who enrolled is always asked, whatever their roles."""
    if selectors.mfa_enrolled(user):
        return MFA_VERIFY
    if mfa_required(user):
        return MFA_ENROLL
    return None


@dataclass(frozen=True)
class MfaEnrollment:
    secret: str
    otpauth_uri: str


def _totp(device: MfaDevice) -> Any:
    import pyotp

    return pyotp.TOTP(decrypt_bytes(bytes(device.secret_encrypted)).decode())


@transaction.atomic
def start_mfa_enrollment(*, user: User) -> MfaEnrollment:
    """Create (or replace) the user's unconfirmed authenticator and return its secret once."""
    import pyotp

    device = MfaDevice.objects.select_for_update().filter(user=user).first()
    if device is not None and device.confirmed_at is not None:
        raise errors.InvalidTransition(
            "Two-step sign-in is already set up. Ask another owner to reset it first.",
            code="mfa_already_enrolled",
        )
    secret = pyotp.random_base32()
    encrypted = encrypt_bytes(secret.encode())
    if device is None:
        MfaDevice.objects.create(user=user, secret_encrypted=encrypted)
    else:
        device.secret_encrypted = encrypted
        device.last_step = 0
        device.save(update_fields=["secret_encrypted", "last_step", "updated_at"])
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=settings.MFA_ISSUER)
    return MfaEnrollment(secret=secret, otpauth_uri=uri)


def _mfa_failure_key(user: User) -> str:
    return f"mfa-failures:{user.pk}"


def _check_mfa_rate_limit(user: User) -> None:
    if cache.get(_mfa_failure_key(user), 0) >= settings.MFA_MAX_FAILURES:
        raise errors.RateLimited(
            "Too many wrong codes. Wait 15 minutes and try again.", code="too_many_attempts"
        )


def _fail_mfa(user: User) -> errors.ValidationError:
    _bump_failures(_mfa_failure_key(user), settings.MFA_WINDOW_SECONDS)
    return errors.ValidationError("That code is not right. Try again.", code="invalid_mfa_code")


def _accept_totp(device: MfaDevice, code: str) -> bool:
    """Accept the current, previous or next 30 s code, never one at or before the last used."""
    import hmac

    totp = _totp(device)
    now_step = int(totp.timecode(timezone.now()))
    code = code.strip().replace(" ", "")
    for step in (now_step - 1, now_step, now_step + 1):
        if step > device.last_step and hmac.compare_digest(str(totp.generate_otp(step)), code):
            device.last_step = step
            device.save(update_fields=["last_step", "updated_at"])
            return True
    return False


def _normalise_recovery_code(code: str) -> str:
    return code.strip().upper().replace("-", "").replace(" ", "")


@transaction.atomic
def confirm_mfa_enrollment(*, user: User, code: str) -> list[str]:
    """Prove the authenticator works; returns the recovery codes (shown once, stored hashed)."""
    _check_mfa_rate_limit(user)
    device = MfaDevice.objects.select_for_update().filter(user=user).first()
    if device is None:
        raise errors.InvalidTransition("Start setting up two-step sign-in first.")
    if device.confirmed_at is not None:
        raise errors.InvalidTransition(
            "Two-step sign-in is already set up.", code="mfa_already_enrolled"
        )
    if not _accept_totp(device, code):
        raise _fail_mfa(user)
    cache.delete(_mfa_failure_key(user))
    device.confirmed_at = timezone.now()
    device.save(update_fields=["confirmed_at", "updated_at"])
    MfaRecoveryCode.objects.filter(user=user).delete()
    codes = [new_code(10) for _ in range(RECOVERY_CODE_COUNT)]
    MfaRecoveryCode.objects.bulk_create(
        MfaRecoveryCode(user=user, code_digest=keyed_digest(c, purpose="mfa-recovery"))
        for c in codes
    )
    for org_id in selectors.organization_ids_for_user(user):
        publish(MfaEnrolled(organization_id=org_id, user_id=user.pk))
    return [f"{c[:5]}-{c[5:]}" for c in codes]


@transaction.atomic
def verify_mfa(*, user: User, code: str = "", recovery_code: str = "") -> str:
    """Second step of a password login. Returns ``"totp"`` or ``"recovery_code"``.

    Wrong codes count toward a per-user lockout (5 per 15 minutes); recovery codes are
    single-use.
    """
    _check_mfa_rate_limit(user)
    device = (
        MfaDevice.objects.select_for_update().filter(user=user, confirmed_at__isnull=False).first()
    )
    if device is None:
        raise errors.InvalidTransition("Two-step sign-in is not set up.", code="mfa_not_enrolled")
    if code:
        if not _accept_totp(device, code):
            raise _fail_mfa(user)
        method = "totp"
    elif recovery_code:
        digest = keyed_digest(_normalise_recovery_code(recovery_code), purpose="mfa-recovery")
        row = (
            MfaRecoveryCode.objects.select_for_update()
            .filter(user=user, code_digest=digest, used_at__isnull=True)
            .first()
        )
        if row is None:
            raise _fail_mfa(user)
        row.used_at = timezone.now()
        row.save(update_fields=["used_at"])
        method = "recovery_code"
    else:
        raise errors.ValidationError(fields={"code": ["Enter the 6-digit code."]})
    cache.delete(_mfa_failure_key(user))
    return method


@transaction.atomic
def reset_mfa(*, location: Any, target: User, actor: User) -> None:
    """Another owner removes a user's authenticator and recovery codes (audited). The user
    enrolls again at their next sign-in."""
    if target.pk == actor.pk:
        raise errors.BusinessRuleViolation(
            "Another owner has to reset your two-step sign-in.", code="mfa_reset_self"
        )
    if not selectors.is_member_at_location(target, location):
        raise errors.NotFound("That person does not work here.")
    removed = MfaDevice.objects.filter(user=target).delete()[0]
    MfaRecoveryCode.objects.filter(user=target).delete()
    if not removed:
        raise errors.InvalidTransition(
            "This person has not set up two-step sign-in.", code="mfa_not_enrolled"
        )
    publish(
        MfaReset(
            organization_id=location.organization_id,
            location_id=location.id,
            user_id=target.pk,
            actor_id=actor.pk,
        )
    )
