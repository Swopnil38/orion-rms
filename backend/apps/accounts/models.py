from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

from apps.core.ids import uuid7
from apps.core.models import TenantModel

from .permissions import Role


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    def create_user(self, email: str, password: str | None = None, **extra: Any) -> User:
        if not email:
            raise ValueError("Users must have an email address")
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email: str, password: str | None = None, **extra: Any) -> User:
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """One User per human; login by email (Architecture §6)."""

    public_id = models.UUIDField(default=uuid7, unique=True, editable=False)
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=200)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)  # Django admin access only
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    def __str__(self) -> str:
        return self.email


class Membership(TenantModel):
    """A role held by a user in an organization, at one location or org-wide (location null)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    location = models.ForeignKey(
        "tenancy.Location", on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    role = models.CharField(max_length=32, choices=Role.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "organization", "location", "role"],
                name="membership_unique_role_at_location",
                nulls_distinct=False,
            )
        ]
        indexes = [models.Index(fields=["user", "organization"])]


class StaffPin(TenantModel):
    """A user's POS/KDS PIN within an organization, stored as a keyed digest.

    PINs are low-entropy, so lockout (not hashing cost) is the main defence; the keyed digest
    allows an indexed lookup and keeps PINs unique per organization.
    """

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="pins")
    pin_digest = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "user"], name="staffpin_one_per_org"),
            models.UniqueConstraint(
                fields=["organization", "pin_digest"], name="staffpin_unique_pin_in_org"
            ),
        ]


class ApprovalToken(TenantModel):
    """A manager's single-use, action-scoped approval given with their PIN (Architecture §6)."""

    location = models.ForeignKey("tenancy.Location", on_delete=models.CASCADE, related_name="+")
    approver = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    requested_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    action = models.CharField(max_length=64)
    token_digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)


class MfaDevice(models.Model):
    """A user's TOTP authenticator (PLT-02 R2). Belongs to the human, not to a tenant.

    The shared secret is encrypted at rest (``core.crypto``). ``last_step`` is the last accepted
    30-second time step, so an observed code cannot be replayed.
    """

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="mfa_device")
    secret_encrypted = models.BinaryField()
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_step = models.BigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"MFA device of user {self.user_id}"


class MfaRecoveryCode(models.Model):
    """Single-use recovery codes, stored only as keyed digests."""

    id = models.UUIDField(primary_key=True, default=uuid7, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="mfa_recovery_codes")
    code_digest = models.CharField(max_length=64, unique=True)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Recovery code of user {self.user_id}"
