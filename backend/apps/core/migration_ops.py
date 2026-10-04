"""Reusable migration operations."""

from django.db import migrations


def append_only(table: str) -> migrations.RunSQL:
    """A trigger that makes the database refuse UPDATE and DELETE on ``table``."""
    fn = f"{table}_append_only"
    return migrations.RunSQL(
        f"""
        CREATE OR REPLACE FUNCTION {fn}() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '{table} is append-only (% blocked)', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER {table}_no_update_delete
            BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION {fn}();
        """,
        f"""
        DROP TRIGGER IF EXISTS {table}_no_update_delete ON {table};
        DROP FUNCTION IF EXISTS {fn}();
        """,
    )
