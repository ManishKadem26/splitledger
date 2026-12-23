# SplitLedger

A double-entry payments ledger behind a shared-expense app for college hostels, clubs and trips.

Splitting a dinner bill looks simple until two people settle the same debt at once, a phone
retries a request on bad Wi-Fi, or ₹100 has to be split three ways. SplitLedger handles these
the way a payments system does: every change is a balanced, permanent ledger entry, every
request is safe to retry, and a separate job keeps proving that the books add up.

![A group's balances, suggested payments and history](docs/screenshots/group.png)

**Stack:** Python 3.11, FastAPI, SQLAlchemy 2.0, PostgreSQL 16, React, TypeScript, Tailwind,
Docker, Prometheus, Grafana, GitHub Actions.

## Run it

You need Docker with Compose v2.24 or later.

```bash
docker compose up --build
```

| What | Where |
| --- | --- |
| Web app | http://localhost:8080 |
| API docs (Swagger) | http://localhost:8080/api/docs |
| Grafana (user `admin`, password `local-dev-only`) | http://localhost:3000 |
| Prometheus and alerts | http://localhost:9090/alerts |

If a port is taken, run `cp .env.example .env` and change it there. `docker compose down`
stops everything; add `-v` to delete the data too.

## Architecture

```mermaid
flowchart LR
    B[Browser] --> N[nginx<br/>web app, rate limit]
    N -->|/api| A[FastAPI<br/>4 worker processes]
    A -->|one transaction per request| D[(PostgreSQL)]
    R[Reconciler<br/>every 5 min] -->|checks a snapshot| D
    P[Prometheus<br/>alert rules] -->|scrape| A
    P -->|scrape| R
    G[Grafana] --> P
```

| Path | Contents |
| --- | --- |
| `backend/app/ledger` | Accounts, entries, postings. The only code that writes to the ledger |
| `backend/app/sharing` | Groups, splits, debt simplification, settlements |
| `backend/app/ops` | Idempotency, audit trail, reconciliation, metrics |
| `backend/app/core` | Settings, security, errors, logging |
| `backend/migrations` | Schema (`0001`) and ledger triggers (`0002`) |
| `frontend` | React app and nginx configuration |
| `ops` | Prometheus, Grafana, Caddy, load test |

## Data model

```mermaid
erDiagram
    users ||--o{ accounts : owns
    users ||--o{ group_members : joins
    groups ||--o{ group_members : has
    groups ||--o{ accounts : has
    accounts ||--o{ postings : "changed by"
    journal_entries ||--|{ postings : "2 or more, sum to 0"
    journal_entries ||--o| expenses : describes
    journal_entries ||--o| journal_entries : reverses
    journal_entries ||--o| audit_log : "recorded in"
    users ||--o{ idempotency_keys : sends

    accounts {
        uuid id
        text kind "member, wallet or external"
        bigint balance "paise"
        bool allow_negative
    }
    postings {
        uuid entry_id
        uuid account_id
        bigint amount "paise, never 0"
    }
```

In a group, a positive balance means the group owes you, and a negative one means you owe.
Asha pays ₹100 for herself, Ben and Chitra:

| Account | Posting (paise) |
| --- | ---: |
| Asha (paid) | +10000 |
| Asha (share) | −3334 |
| Ben (share) | −3333 |
| Chitra (share) | −3333 |
| **Sum** | **0** |

## Design decisions

**The database enforces the ledger rules, not only Python.** A deferred trigger checks at commit
that each entry has at least two postings that sum to zero. Other triggers refuse updates and
deletes, and refuse new postings on an entry that is already committed. A script or a second
service that skips our code still cannot break the books.

**Append-only.** A mistake is corrected by posting its mirror image, and both stay visible. A
unique constraint means an entry can be reversed only once.

**Whole paise in `BIGINT`.** Floats cannot represent most decimal fractions: `0.1 + 0.2` is not
`0.3`. Splits use the largest-remainder method, so ₹100 between three people is
3334 + 3333 + 3333 and no paisa appears or disappears.

**Pessimistic row locks, taken in account ID order.** Each operation runs
`SELECT … ORDER BY id FOR UPDATE` on every account it will change. The alternative, a version
column with retries, is good when conflicts are rare. Here a busy group touches the same few
rows over and over, so many attempts would be wasted, and every caller would need retry logic.
The fixed order prevents deadlocks: two transfers in opposite directions both lock the same
account first. A Python `threading.Lock` would not work, because each worker process has its
own memory. Only the database is shared.

**Idempotency lives in the same transaction as the money.** Each money-moving `POST` needs an
`Idempotency-Key`, and `(user_id, key)` is a primary key. When two identical requests race, the
second insert waits inside Postgres until the first transaction ends, then returns the stored
response. If the first one crashed, its key was rolled back too, so there is no "in progress"
state to clean up. The same key with a different body gets a 422.

**Stored balances, checked by reconciliation.** Summing every posting on each read gets slower
as history grows, so each account keeps its balance, updated in the same transaction. A separate
process recomputes everything from the postings every five minutes and raises an alert on any
difference. It never repairs anything itself, because that could hide a bug. It is separate
because a scheduler inside the API would start once per worker.

**Fewest payments, exactly, for small groups.** Finding the minimum is NP-hard. With up to 12
people who have a balance, a bitmask search finds the true minimum. Above that, a greedy method
needs at most n − 1 payments.

**Synchronous SQLAlchemy.** Postgres does the hard work, and transaction code is easier to read
and debug without `async`. The cost is one thread per request in progress, so concurrency is
limited by the thread and connection pools.

**Changes from the usual choices.** Password hashing uses `argon2-cffi` directly, because
`passlib` is no longer maintained. Tests use `httpx2`, which FastAPI's test client now expects
in place of `httpx`.

## API

Everything is documented at `/api/docs`. The operations that move money:

| Request | Does |
| --- | --- |
| `POST /api/v1/groups/{id}/expenses` | Adds an expense, split equally, by amount or by percentage |
| `POST /api/v1/groups/{id}/settlements` | Records a payment between two members |
| `POST /api/v1/groups/{id}/entries/{id}/reversal` | Undoes an entry |
| `POST /api/v1/transfers` | Moves money between demo wallets |
| `POST /api/v1/wallet/top-ups` | Adds pretend money |

Errors are [RFC 7807](https://www.rfc-editor.org/rfc/rfc7807) problem details with a request ID
that also appears in the logs and the audit trail:

```json
{
  "type": "urn:splitledger:problem:settlement-exceeds-debt",
  "title": "Settlement is more than is owed",
  "status": 409,
  "detail": "This is more than the payer owes or the receiver is owed. Refresh the balances.",
  "instance": "/api/v1/groups/6f1c…/settlements",
  "request_id": "33157d479235477a9759bb2dbe73f03c"
}
```

### Demo wallet

Settling up normally records a UPI or cash payment made outside the app. The wallet exists to
show overdraft protection and transfers under load. **Its money is pretend.** Holding real
customer money is a regulated activity, so top-ups are off by default in production
(`DEMO_WALLET_ENABLED`).

## Tests

You need [uv](https://docs.astral.sh/uv/getting-started/installation/) and a running Docker,
which the tests use to start a throwaway Postgres.

```bash
cd backend
uv sync
uv run pytest                   # everything
uv run pytest tests/unit        # no Docker needed

cd ../frontend
npm ci && npm test
```

| Test | Proves |
| --- | --- |
| 1,000 simultaneous transfers against a 4-worker server | Money is conserved, no update is lost, no wallet goes below zero, nothing deadlocks |
| The same key sent 50 times at once | One entry, 50 identical answers |
| 20 attempts at once to settle one debt | One succeeds, 19 are refused |
| Property-based tests (Hypothesis) | Splits always sum to the total; suggested payments always settle everyone |
| Ledger rules, using raw SQL | The database refuses unbalanced, edited, deleted and late postings |
| Reconciliation on damaged data | Changed balances, changed postings and missing postings are all detected |

To see why the locks matter, delete `.with_for_update()` in `backend/app/ledger/service.py` and
run `uv run pytest tests/concurrency`. Then put it back.

### Work on the code

```bash
cd backend && uv run pre-commit install     # ruff, mypy and file checks on each commit

docker compose up db migrate api            # from the repository root
cd frontend && npm run dev                  # http://localhost:5173, reloads as you edit
```

### Load test

With the system running, from `backend/`:

```bash
uv run --group load locust -f ../ops/loadtest/locustfile.py --headless \
    --host http://localhost:8000 --users 100 --spawn-rate 10 --run-time 2m
```

## Operations

- [docs/RUNBOOK.md](docs/RUNBOOK.md): what each alert means and what to do
- [docs/DEPLOY.md](docs/DEPLOY.md): deploying to AWS, backups and restores

## Known limits

- **Tokens cannot be revoked.** They are checked without a database lookup and expire after two
  hours. Revoking them would need a session table or a deny list.
- **No email verification or password reset.** Both need an email provider.
- **Nobody can leave a group**, and invite codes do not expire.
- **The app connects as the owner of the tables,** so a determined attacker with its password
  could switch the triggers off. The next step is a second database role that can only insert
  and read ledger rows.
- **Every demo top-up locks the same external account,** so top-ups wait for each other under
  load. Splitting that account into several would fix it.
- **Reconciliation reads the whole ledger.** With many millions of postings it should start from
  a daily checkpoint.
- **Alerts show in Prometheus but are not sent anywhere.** Sending them needs Alertmanager.

## Results and usage

<!-- Fill in only numbers you measured yourself, and say what you measured them on. -->

**Load test:** TODO

| Machine | Users | Requests/sec | p95 latency | Failures |
| --- | ---: | ---: | ---: | ---: |
| TODO | TODO | TODO | TODO | TODO |

**Real usage:** TODO (groups, students, entries recorded, and since when)
