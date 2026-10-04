from django.db import migrations

from apps.core.migration_ops import append_only


class Migration(migrations.Migration):
    """Payment history and drawer ledgers refuse UPDATE and DELETE at the database level."""

    dependencies = [("payments", "0001_initial")]

    operations = [
        append_only("payments_paymententry"),
        append_only("payments_drawermovement"),
    ]
