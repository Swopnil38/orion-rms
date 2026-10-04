from django.db import migrations

from apps.core.migration_ops import append_only


class Migration(migrations.Migration):
    """INV-02: the stock ledger refuses UPDATE and DELETE at the database level."""

    dependencies = [("inventory", "0001_initial")]

    operations = [append_only("inventory_stockmovement")]
