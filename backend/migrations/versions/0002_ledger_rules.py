"""ledger rules: triggers that keep the ledger balanced and append-only

These hold for every client of the database, including psql and future services,
not only for our Python code.

Revision ID: 0002
Revises: 0001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APPEND_ONLY_TABLES = ("journal_entries", "postings", "expenses", "audit_log")


def upgrade() -> None:
    # Deferred to commit, because an entry is unbalanced until its last posting is in.
    # Also fires for the entry row, so an entry with no postings is caught too.
    op.execute("""
        CREATE FUNCTION check_entry_balanced() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            entry uuid;
            posting_count bigint;
            total numeric;
        BEGIN
            IF TG_TABLE_NAME = 'postings' THEN
                entry := NEW.entry_id;
            ELSE
                entry := NEW.id;
            END IF;
            SELECT count(*), coalesce(sum(amount), 0) INTO posting_count, total
            FROM postings WHERE entry_id = entry;
            IF posting_count < 2 OR total <> 0 THEN
                RAISE EXCEPTION 'journal entry % is not balanced: % postings, sum %',
                    entry, posting_count, total USING ERRCODE = 'check_violation';
            END IF;
            RETURN NULL;
        END $$
    """)
    for table in ("journal_entries", "postings"):
        op.execute(f"""
            CREATE CONSTRAINT TRIGGER {table}_balanced AFTER INSERT ON {table}
            DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION check_entry_balanced()
        """)

    # Without this, a balanced pair of postings could be added to an old entry,
    # which would rewrite history without updating a single row.
    op.execute("""
        CREATE FUNCTION check_entry_open() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM journal_entries
                WHERE id = NEW.entry_id AND txid = txid_current()
            ) THEN
                RAISE EXCEPTION 'journal entry % is already committed', NEW.entry_id
                    USING ERRCODE = 'restrict_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER postings_entry_open BEFORE INSERT ON postings
        FOR EACH ROW EXECUTE FUNCTION check_entry_open()
    """)

    op.execute("""
        CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% is append-only: % refused', TG_TABLE_NAME, TG_OP
                USING ERRCODE = 'restrict_violation';
        END $$
    """)
    for table in APPEND_ONLY_TABLES:
        op.execute(f"""
            CREATE TRIGGER {table}_append_only
            BEFORE UPDATE OR DELETE OR TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION refuse_change()
        """)

    op.execute("""
        INSERT INTO accounts (id, kind, allow_negative, balance)
        VALUES (gen_random_uuid(), 'external', true, 0)
    """)


def downgrade() -> None:
    op.execute("DELETE FROM accounts WHERE kind = 'external'")
    for table in APPEND_ONLY_TABLES:
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
    op.execute("DROP TRIGGER postings_entry_open ON postings")
    for table in ("journal_entries", "postings"):
        op.execute(f"DROP TRIGGER {table}_balanced ON {table}")
    op.execute("DROP FUNCTION refuse_change, check_entry_open, check_entry_balanced")
