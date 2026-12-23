"""Reconciliation: proves that the ledger still adds up.

    python -m app.ops.reconcile              run once; exit code 1 on a mismatch (for cron)
    python -m app.ops.reconcile --every 300  run forever and serve metrics on port 9100

It runs as its own process. A scheduler inside the API would start one copy in every
worker. It only reports: repairing money automatically could hide the bug, or make
things worse. docs/RUNBOOK.md describes the repair.
"""

import argparse
import logging
import signal
import sys
import threading
import time
from dataclasses import dataclass
from uuid import UUID

from prometheus_client import Counter, Gauge, start_http_server
from sqlalchemy import delete, func, literal, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_engine
from app.ledger.models import Account, JournalEntry, Posting
from app.ops.models import IdempotencyRecord, ReconciliationRun

logger = logging.getLogger("app.reconcile")

MISMATCHES = Gauge(
    "splitledger_reconciliation_mismatches", "Mismatches found by the last run.", ["check"]
)
LAST_SUCCESS = Gauge(
    "splitledger_reconciliation_last_completed_timestamp_seconds",
    "When reconciliation last ran to completion, whatever it found.",
)
FAILURES = Counter("splitledger_reconciliation_failures_total", "Runs that crashed.")

SAMPLE_SIZE = 20  # enough IDs to start an investigation without flooding the log


@dataclass(frozen=True, slots=True)
class Report:
    entries_checked: int
    accounts_checked: int
    unbalanced_entries: list[UUID]
    drifted_accounts: list[UUID]

    @property
    def ok(self) -> bool:
        return not self.unbalanced_entries and not self.drifted_accounts


def check_ledger(session: Session) -> Report:
    """Recompute everything from the postings.

    The session must see one snapshot (REPEATABLE READ). Otherwise a transfer that
    commits between two queries would look like a mismatch.
    """
    unbalanced = session.scalars(
        select(JournalEntry.id)
        .outerjoin(Posting, Posting.entry_id == JournalEntry.id)
        .group_by(JournalEntry.id)
        .having((func.count(Posting.id) < 2) | (func.coalesce(func.sum(Posting.amount), 0) != 0))
    ).all()
    actual = func.coalesce(func.sum(Posting.amount), literal(0))
    drifted = session.scalars(
        select(Account.id)
        .outerjoin(Posting, Posting.account_id == Account.id)
        .group_by(Account.id)
        .having(Account.balance != actual)
    ).all()
    return Report(
        entries_checked=session.scalar(select(func.count()).select_from(JournalEntry)) or 0,
        accounts_checked=session.scalar(select(func.count()).select_from(Account)) or 0,
        unbalanced_entries=list(unbalanced),
        drifted_accounts=list(drifted),
    )


def run_once() -> Report:
    # A full scan can outlast the short timeout that protects web requests.
    snapshot = get_engine().execution_options(isolation_level="REPEATABLE READ")
    with Session(snapshot) as session:
        session.execute(text("SET LOCAL statement_timeout = '10min'"))
        report = check_ledger(session)
        details = {
            "unbalanced_entries": [str(i) for i in report.unbalanced_entries[:SAMPLE_SIZE]],
            "drifted_accounts": [str(i) for i in report.drifted_accounts[:SAMPLE_SIZE]],
        }
        session.add(
            ReconciliationRun(
                entries_checked=report.entries_checked,
                accounts_checked=report.accounts_checked,
                unbalanced_entries=len(report.unbalanced_entries),
                drifted_accounts=len(report.drifted_accounts),
                details=details,
            )
        )
        session.commit()

    MISMATCHES.labels("unbalanced_entries").set(len(report.unbalanced_entries))
    MISMATCHES.labels("drifted_accounts").set(len(report.drifted_accounts))
    LAST_SUCCESS.set(time.time())
    logger.log(
        logging.INFO if report.ok else logging.CRITICAL,
        "reconciliation passed" if report.ok else "RECONCILIATION MISMATCH",
        extra={
            "data": {
                "entries_checked": report.entries_checked,
                "accounts_checked": report.accounts_checked,
                **details,
            }
        },
    )
    return report


def delete_old_idempotency_keys(days: int = 30) -> None:
    """No client retries a request a month later, so these only take up space."""
    with Session(get_engine()) as session:
        session.execute(
            delete(IdempotencyRecord).where(
                IdempotencyRecord.created_at < func.now() - func.make_interval(0, 0, 0, days)
            )
        )
        session.commit()


def run_forever(every_seconds: int) -> None:
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    start_http_server(9100)
    while not stop.is_set():
        try:
            run_once()
            delete_old_idempotency_keys()
        except Exception:  # keep going: the next run may work, and an alert covers the gap
            FAILURES.inc()
            logger.exception("Reconciliation could not run")
        stop.wait(every_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="Check that the ledger adds up.")
    parser.add_argument("--every", type=int, metavar="SECONDS", help="repeat until stopped")
    args = parser.parse_args()
    configure_logging(get_settings().log_level)
    if args.every:
        run_forever(args.every)
    else:
        sys.exit(0 if run_once().ok else 1)


if __name__ == "__main__":
    main()
