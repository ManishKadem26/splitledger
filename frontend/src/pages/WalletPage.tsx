import { type FormEvent, useState } from "react";
import { ErrorNote, Field, formatDate, Loading } from "../components/ui";
import type { WalletLine } from "../lib/api";
import { useMoneyAction, usePages, useResource } from "../lib/hooks";
import { formatPaise, parseHundredths } from "../lib/money";

export function WalletPage() {
  const wallet = useResource<{ balance_paise: number }>("/wallet");
  const history = usePages<WalletLine>("/wallet/history");
  const [amount, setAmount] = useState("");
  const { busy, error, fail, send } = useMoneyAction();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const paise = parseHundredths(amount);
    if (!paise) return fail("Enter an amount such as 250 or 99.50.");
    void send("/wallet/top-ups", { amount_paise: paise }, () => {
      setAmount("");
      wallet.reload();
      history.reload();
    });
  };

  if (!wallet.data || !history.items) return <Loading error={wallet.error ?? history.error} />;
  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <h1>Demo wallet</h1>
      <p className="bg-marker px-3 py-2">
        This is pretend money for trying things out. It cannot be paid in or taken out.
      </p>
      <section className="sheet">
        <p className="text-soft">Balance</p>
        <p className="text-4xl font-bold">{formatPaise(wallet.data.balance_paise)}</p>
        <form onSubmit={submit} className="mt-4 space-y-3">
          <Field label="Add pretend money, in ₹">
            {(id) => (
              <div className="flex gap-2">
                <input
                  id={id}
                  className="field min-w-0"
                  inputMode="decimal"
                  required
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                />
                <button className="button shrink-0" disabled={busy}>
                  Add money
                </button>
              </div>
            )}
          </Field>
          <ErrorNote>{error}</ErrorNote>
        </form>
      </section>
      <section className="sheet">
        <h2>History</h2>
        <ul className="mt-2">
          {history.items.map((line) => (
            <li
              key={line.id}
              className="flex justify-between gap-4 border-b border-rule py-2 last:border-0"
            >
              <span className="min-w-0">
                <span className="block break-words">{line.description}</span>
                <span className="text-sm text-soft">{formatDate(line.created_at)}</span>
              </span>
              <span className={`font-semibold ${line.amount_paise < 0 ? "text-owes" : "text-owed"}`}>
                {line.amount_paise < 0 ? "−" : "+"}
                {formatPaise(Math.abs(line.amount_paise))}
              </span>
            </li>
          ))}
          {history.items.length === 0 && <li className="py-2 text-soft">Nothing yet.</li>}
        </ul>
        {history.hasMore && (
          <button
            className="button button-plain button-small mt-3"
            onClick={() => void history.loadMore()}
          >
            Show more
          </button>
        )}
      </section>
    </div>
  );
}
