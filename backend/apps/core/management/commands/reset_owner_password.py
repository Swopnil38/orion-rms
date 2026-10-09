"""Set a new password for an existing owner from ``ORION_OWNER_PASSWORD`` (operator recovery).

Use when nobody can sign in, for example the first deploy was created with a different password
than the one you remember::

    ORION_OWNER_PASSWORD='a-new-long-passphrase' python manage.py reset_owner_password \\
        --email owner@example.com

The password is read from the environment, never a flag. Only users that hold an owner role can
be reset this way. Two-step sign-in stays as it was; this does not touch authenticator devices.
"""

import os
from typing import Any

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import Membership, User
from apps.accounts.permissions import Role


class Command(BaseCommand):
    help = "Set a new password for an existing owner account (reads ORION_OWNER_PASSWORD)."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--email", required=True)

    def handle(self, *args: Any, **opts: Any) -> None:
        email = opts["email"].strip().lower()
        user = User.objects.filter(email__iexact=email).first()
        if user is None or not Membership.objects.filter(user=user, role=Role.OWNER).exists():
            raise CommandError("No owner account with that email.")
        password = os.environ.get("ORION_OWNER_PASSWORD", "").strip()
        if not password:
            raise CommandError("Set ORION_OWNER_PASSWORD to the new password.")
        try:
            validate_password(password, user)
        except DjangoValidationError as exc:
            raise CommandError("; ".join(exc.messages)) from exc
        user.set_password(password)
        user.save(update_fields=["password"])
        self.stdout.write(self.style.SUCCESS("Owner password updated."))
