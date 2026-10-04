"""PLT-05 groundwork: audit entries are append-only in the model and in the database."""

import pytest
from django.db import DatabaseError, connection, transaction

from apps.audit import services
from apps.audit.models import AuditEntry

pytestmark = pytest.mark.django_db


def _entry(tenant) -> AuditEntry:  # type: ignore[no-untyped-def]
    return services.record(
        organization_id=tenant.org.id,
        action="test.action",
        object_type="thing",
        object_id="1",
        after={"x": 1},
    )


def test_model_refuses_update_and_delete(tenant_a) -> None:  # type: ignore[no-untyped-def]
    entry = _entry(tenant_a)
    entry.reason = "changed"
    with pytest.raises(PermissionError):
        entry.save()
    with pytest.raises(PermissionError):
        entry.delete()


def test_database_refuses_update_and_delete(tenant_a) -> None:  # type: ignore[no-untyped-def]
    entry = _entry(tenant_a)
    for sql in (
        "UPDATE audit_auditentry SET reason = 'x' WHERE id = %s",
        "DELETE FROM audit_auditentry WHERE id = %s",
    ):
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cur:
            cur.execute(sql, [entry.id])
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditEntry.objects.filter(pk=entry.pk).update(reason="bulk")


def test_role_grants_are_audited(tenant_a, django_capture_on_commit_callbacks) -> None:  # type: ignore[no-untyped-def]
    from apps.accounts import services as accounts_services

    with django_capture_on_commit_callbacks(execute=True):
        accounts_services.grant_role(
            user=tenant_a.user("cook"),
            organization=tenant_a.org,
            role="staff",
            location=tenant_a.location,
            actor=tenant_a.user("gm"),
        )
    assert AuditEntry.objects.filter(
        action="permission.role_granted", actor=tenant_a.user("gm"), after={"role": "staff"}
    ).exists()
