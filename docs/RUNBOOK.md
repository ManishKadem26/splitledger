# Runbook

Alerts are defined in `ops/prometheus/alerts.yml`. See them at http://localhost:9090/alerts and
the dashboard at http://localhost:3000.

Commands assume you are in the repository root. In production, first run:

```bash
export COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml
```

Useful for everything below:

```bash
docker compose ps
docker compose logs --since 15m api
docker compose logs api | grep REQUEST_ID          # follow one request
docker compose exec db psql -U splitledger splitledger
```

## LedgerMismatch

**Means:** the books do not add up. Either an entry's postings do not sum to zero
(`unbalanced_entries`), or an account's stored balance differs from its postings
(`drifted_accounts`). The triggers and locks should make this impossible, so treat it as a bug
or as someone changing the database directly.

**1. Stop new writes** so that it cannot spread. The site goes down, which is better than wrong
balances.

```bash
docker compose stop api
```

**2. Save the evidence.**

```bash
docker compose exec -T db pg_dump -U splitledger -Fc splitledger > incident.dump
docker compose logs --no-color api reconciler > incident.log
```

**3. Find what is wrong.**

```sql
-- When did it start, and which rows?
SELECT id, finished_at, unbalanced_entries, drifted_accounts, details
FROM reconciliation_runs ORDER BY id DESC LIMIT 20;

-- Accounts whose balance has drifted, and by how much
SELECT a.id, a.kind, a.user_id, a.balance AS stored,
       coalesce(sum(p.amount), 0) AS from_postings,
       a.balance - coalesce(sum(p.amount), 0) AS drift
FROM accounts a LEFT JOIN postings p ON p.account_id = a.id
GROUP BY a.id HAVING a.balance <> coalesce(sum(p.amount), 0);

-- Entries that do not balance
SELECT e.id, e.kind, e.created_at, count(p.id), sum(p.amount)
FROM journal_entries e LEFT JOIN postings p ON p.entry_id = e.id
GROUP BY e.id HAVING count(p.id) < 2 OR sum(p.amount) <> 0;

-- What happened to one account, with the request behind each change
SELECT p.id, p.amount, e.kind, e.created_at, l.actor_id, l.request_id
FROM postings p
JOIN journal_entries e ON e.id = p.entry_id
LEFT JOIN audit_log l ON l.entry_id = e.id
WHERE p.account_id = 'ACCOUNT_ID' ORDER BY p.id DESC LIMIT 50;

-- Are the triggers still there and enabled? Expect 7 rows, all with tgenabled = 'O'.
SELECT tgrelid::regclass, tgname, tgenabled FROM pg_trigger WHERE NOT tgisinternal;
```

**4. Find the cause before repairing anything.** Compare the time it started with deployments,
migrations and manual database access. The drift is often the exact amount of one entry.

**5. Repair.**

- *Drifted balance:* postings are the source of truth, so recompute the balance from them.

  ```sql
  BEGIN;
  SELECT balance FROM accounts WHERE id = 'ACCOUNT_ID' FOR UPDATE;
  UPDATE accounts SET balance =
      (SELECT coalesce(sum(amount), 0) FROM postings WHERE account_id = accounts.id)
  WHERE id = 'ACCOUNT_ID';
  COMMIT;
  ```

- *Unbalanced entry:* someone bypassed the triggers. Do not edit rows. Compare with a backup
  from before the incident, and agree on the correction with a second person.

**6. Confirm, then reopen.**

```bash
docker compose run --rm reconciler python -m app.ops.reconcile    # must exit with 0
docker compose start api
```

Write down what happened, the cause, and the test that would have caught it.

## ReconciliationStale

**Means:** no check has finished for over 30 minutes, so a mismatch could go unnoticed.

```bash
docker compose ps reconciler
docker compose logs --tail 50 reconciler
docker compose restart reconciler
```

If the log says `Reconciliation could not run`, read the exception. A connection error means a
database problem. A statement timeout means the ledger has outgrown a full scan: raise the
timeout in `app/ops/reconcile.py`, and plan for daily checkpoints.

## ApiDown

**Means:** Prometheus could not read `/metrics` for two minutes.

```bash
docker compose ps api
docker compose logs --tail 50 api
curl -i localhost:8000/health/live      # in production: docker compose exec web wget -qO- http://api:8000/health/live
```

- *Restarting in a loop:* usually configuration. The log shows a `ValidationError` naming the
  missing or refused setting.
- *Started after a deployment:* roll back (see `docs/DEPLOY.md`).
- *Running but not answering:* check memory with `docker stats --no-stream`, then restart it.

## HighErrorRate

**Means:** over 5% of requests got a 5xx response for five minutes. Money is not at risk: a
failed request rolls back completely, and clients retry with the same key.

```bash
docker compose logs --since 15m api | grep '"level": "ERROR"' | tail -20
curl -i localhost:8000/health/ready     # 503 means the database is the problem
```

- *503, `Database unavailable`:* check that `db` is running, has disk space (`df -h`) and has
  free connections. Workers × (pool size + overflow) must stay below `max_connections`:
  4 × 15 = 60 of 100.
- *503 with `lock timeout`:* something is holding a row lock. Find it with the query under
  HighLatency.
- *500, `Unhandled error`:* a bug. Search the logs for the `request_id`, and roll back if it
  came with a deployment.

## HighLatency

**Means:** the slowest 5% of requests took over a second for ten minutes. Usually sessions are
waiting for each other's locks, or the machine is out of CPU.

```sql
-- Who is blocked, and by whom?
SELECT pid, pg_blocking_pids(pid) AS blocked_by, state, now() - xact_start AS running_for,
       left(query, 80) AS query
FROM pg_stat_activity
WHERE datname = current_database() AND state <> 'idle'
ORDER BY xact_start;
```

- *One session blocks many for a long time:* `SELECT pg_terminate_backend(PID);`. Its
  transaction rolls back, so this is safe for the ledger. Abandoned transactions also end by
  themselves after 30 seconds.
- *No blocking and the CPU is full:* use a larger instance, or fewer workers if there are more
  workers than cores.
