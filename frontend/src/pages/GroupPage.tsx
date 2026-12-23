import { useState } from "react";
import { Link, useParams } from "react-router";
import { ExpenseDialog } from "../components/ExpenseDialog";
import { SettleDialog } from "../components/SettleDialog";
import { TAccount } from "../components/TAccount";
import { Dialog, ErrorNote, formatDate, FormButtons, Loading } from "../components/ui";
import type { AuditItem, Entry, Group, Me, Payment } from "../lib/api";
import { useMoneyAction, usePages, useResource } from "../lib/hooks";
import { formatPaise } from "../lib/money";

function describe(entry: Entry, nameOf: (id: string) => string): string {
  if (entry.kind === "expense" && entry.paid_by) {
    const people = new Set(entry.lines.filter((l) => l.amount_paise < 0).map((l) => l.user_id));
    return `${nameOf(entry.paid_by)} paid, split between ${people.size}`;
  }
  if (entry.kind === "settlement") {
    const from = entry.lines.find((l) => l.amount_paise > 0);
    const to = entry.lines.find((l) => l.amount_paise < 0);
    if (from && to) return `${nameOf(from.user_id)} paid ${nameOf(to.user_id).replace(/^You$/, "you")}`;
  }
  return `Undone by ${nameOf(entry.created_by).replace(/^You$/, "you")}`;
}

function UndoDialog({
  groupId,
  entry,
  onClose,
  onSaved,
}: {
  groupId: string;
  entry: Entry;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { busy, error, send } = useMoneyAction();
  return (
    <Dialog title="Undo this entry?" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          void send(`/groups/${groupId}/entries/${entry.id}/reversal`, undefined, onSaved);
        }}
      >
        <p>
          {entry.description}, {formatPaise(entry.total_paise)}. Balances go back to how they were
          without it. Both the entry and the undo stay in the history.
        </p>
        <ErrorNote>{error}</ErrorNote>
        <FormButtons busy={busy} label="Undo entry" onCancel={onClose} />
      </form>
    </Dialog>
  );
}

function AuditTrail({ groupId }: { groupId: string }) {
  const { items, error, hasMore, loadMore } = usePages<AuditItem>(`/groups/${groupId}/audit`);
  if (!items) return <Loading error={error} />;
  return (
    <>
      <ul className="mt-3 text-sm">
        {items.map((item) => (
          <li key={item.id} className="border-b border-rule py-2 last:border-0">
            <p>
              {item.actor_name} recorded {item.action === "expense" ? "an" : "a"} {item.action}
              {typeof item.details.amount_paise === "number" &&
                ` of ${formatPaise(item.details.amount_paise)}`}
            </p>
            <p className="break-all text-soft">
              {formatDate(item.at)}, request {item.request_id}
            </p>
          </li>
        ))}
        {items.length === 0 && <li className="py-2 text-soft">Nothing recorded yet.</li>}
      </ul>
      {hasMore && (
        <button className="button button-plain button-small" onClick={() => void loadMore()}>
          Show more
        </button>
      )}
    </>
  );
}

type Open = { type: "expense" } | { type: "settle"; payment: Payment } | { type: "undo"; entry: Entry };

export function GroupPage({ me }: { me: Me }) {
  const { groupId = "" } = useParams();
  const group = useResource<Group>(`/groups/${groupId}`);
  const entries = usePages<Entry>(`/groups/${groupId}/entries`);
  const [open, setOpen] = useState<Open>();
  const [showAudit, setShowAudit] = useState(false);
  const [saves, setSaves] = useState(0);
  const [copied, setCopied] = useState(false);

  if (!group.data) return <Loading error={group.error} />;
  const { data } = group;

  const nameOf = (id: string) =>
    id === me.id ? "You" : (data.members.find((m) => m.user_id === id)?.name ?? "Someone");
  const close = () => setOpen(undefined);
  const saved = () => {
    close();
    group.reload();
    entries.reload();
    setSaves((n) => n + 1); // remounts the audit trail
  };

  return (
    <>
      <p className="mb-1">
        <Link to="/" className="underline underline-offset-4">
          All groups
        </Link>
      </p>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <h1 className="min-w-0 break-words">{data.name}</h1>
        <button className="button" onClick={() => setOpen({ type: "expense" })}>
          Add expense
        </button>
      </div>

      <div className="grid items-start gap-8 lg:grid-cols-2">
        <div className="space-y-8">
          <section className="sheet" aria-label="Balances">
            <TAccount members={data.members} meId={me.id} />
          </section>

          <section className="sheet">
            <h2>Settle up</h2>
            {data.suggested_payments.length === 0 ? (
              <p className="mt-2 text-soft">Everyone is settled.</p>
            ) : (
              <>
                <p className="mt-1 text-soft">These payments clear every balance:</p>
                <ul className="mt-2">
                  {data.suggested_payments.map((p) => {
                    const mine = p.from_user_id === me.id || p.to_user_id === me.id;
                    return (
                      <li
                        key={p.from_user_id + p.to_user_id}
                        className="flex min-h-14 items-center justify-between gap-3 border-b border-rule py-2 last:border-0"
                      >
                        <span className="min-w-0">
                          {nameOf(p.from_user_id)} {p.from_user_id === me.id ? "pay" : "pays"}{" "}
                          {p.to_user_id === me.id ? "you" : nameOf(p.to_user_id)}{" "}
                          <strong className={mine ? "bg-marker px-1" : ""}>
                            {formatPaise(p.amount_paise)}
                          </strong>
                        </span>
                        {mine && (
                          <button
                            className="button button-plain button-small shrink-0"
                            onClick={() => setOpen({ type: "settle", payment: p })}
                          >
                            Record payment
                          </button>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </>
            )}
          </section>

          <section className="sheet">
            <h2>Invite people</h2>
            <p className="mt-1 text-soft">Anyone with this code can join and see the group.</p>
            <div className="mt-3 flex items-center gap-3">
              <code className="bg-page px-3 py-2 font-sans text-lg font-semibold break-all">
                {data.invite_code}
              </code>
              <button
                className="button button-plain button-small"
                onClick={() => {
                  // The clipboard needs HTTPS or localhost. The code can still be selected.
                  void navigator.clipboard?.writeText(data.invite_code).then(() => setCopied(true));
                }}
              >
                {copied ? "Copied" : "Copy code"}
              </button>
            </div>
          </section>
        </div>

        <section className="sheet">
          <h2>History</h2>
          {!entries.items ? (
            <Loading error={entries.error} />
          ) : (
            <ul className="mt-2">
              {entries.items.map((entry) => {
                const mine = entry.lines
                  .filter((l) => l.user_id === me.id)
                  .reduce((sum, l) => sum + l.amount_paise, 0);
                const undone = entry.reversed_by_entry_id !== null;
                return (
                  <li key={entry.id} className="border-b border-rule py-3 last:border-0">
                    <div className="flex justify-between gap-4">
                      <p className={`min-w-0 font-semibold break-words ${undone ? "line-through" : ""}`}>
                        {entry.kind === "reversal" && "Undo: "}
                        {entry.description}
                      </p>
                      <p className={`font-semibold ${undone ? "line-through" : ""}`}>
                        {formatPaise(entry.total_paise)}
                      </p>
                    </div>
                    <div className="flex justify-between gap-4 text-sm">
                      <p className="text-soft">
                        {describe(entry, nameOf)}
                        <br />
                        {formatDate(entry.created_at)}
                      </p>
                      <div className="shrink-0 text-right">
                        {mine !== 0 && (
                          <p className={mine < 0 ? "text-owes" : "text-owed"}>
                            Your balance {mine < 0 ? "−" : "+"}
                            {formatPaise(Math.abs(mine))}
                          </p>
                        )}
                        {entry.can_reverse && (
                          <button
                            className="min-h-8 cursor-pointer underline underline-offset-4"
                            onClick={() => setOpen({ type: "undo", entry })}
                          >
                            Undo
                          </button>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
              {entries.items.length === 0 && (
                <li className="py-2 text-soft">Add the first expense to start the books.</li>
              )}
            </ul>
          )}
          {entries.hasMore && (
            <button
              className="button button-plain button-small mt-3"
              onClick={() => void entries.loadMore()}
            >
              Show more
            </button>
          )}
          <div className="mt-4 border-t border-ink pt-3">
            <button
              className="min-h-9 cursor-pointer underline underline-offset-4"
              aria-expanded={showAudit}
              onClick={() => setShowAudit(!showAudit)}
            >
              {showAudit ? "Hide audit trail" : "Show audit trail"}
            </button>
            {showAudit && <AuditTrail key={saves} groupId={groupId} />}
          </div>
        </section>
      </div>

      {open?.type === "expense" && (
        <ExpenseDialog group={data} meId={me.id} onClose={close} onSaved={saved} />
      )}
      {open?.type === "settle" && (
        <SettleDialog
          group={data}
          payment={open.payment}
          canUseWallet={me.demo_wallet_enabled && open.payment.from_user_id === me.id}
          nameOf={nameOf}
          onClose={close}
          onSaved={saved}
        />
      )}
      {open?.type === "undo" && (
        <UndoDialog groupId={groupId} entry={open.entry} onClose={close} onSaved={saved} />
      )}
    </>
  );
}
