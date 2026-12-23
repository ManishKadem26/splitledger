import type { Member } from "../lib/api";
import { formatPaise } from "../lib/money";

/**
 * Balances drawn as a T-account, the form bookkeepers use: one side owes, the other is
 * owed. The two totals always match, so the page shows that the books balance.
 */
export function TAccount({ members, meId }: { members: Member[]; meId: string }) {
  const owes = members.filter((m) => m.balance_paise < 0);
  const owed = members.filter((m) => m.balance_paise > 0);
  const settled = members.filter((m) => m.balance_paise === 0);
  const total = owed.reduce((sum, m) => sum + m.balance_paise, 0);

  const side = (title: string, people: Member[], color: string) => (
    <section className="flex min-w-0 flex-col first:border-r-2 first:border-ink first:pr-3 last:pl-3 sm:first:pr-5 sm:last:pl-5">
      <h3 className="-mx-3 border-b-2 border-ink px-3 pb-1 font-semibold sm:-mx-5 sm:px-5">
        {title}
      </h3>
      <ul className="grow py-1">
        {people.map((m) => (
          <li
            key={m.user_id}
            className="flex flex-wrap items-baseline justify-between gap-x-3 border-b border-rule py-2 last:border-0"
          >
            <span className="min-w-0 break-words">
              {m.name}
              {m.user_id === meId && " (you)"}
            </span>
            <span className={`ml-auto text-lg font-bold ${color}`}>
              {formatPaise(Math.abs(m.balance_paise))}
            </span>
          </li>
        ))}
        {people.length === 0 && <li className="py-2 text-soft">Nobody</li>}
      </ul>
      <p className="flex flex-wrap justify-between gap-x-3 border-t border-ink pt-1">
        <span className="text-soft">Total</span>
        <span className="ml-auto border-b-4 border-double border-ink font-bold">
          {formatPaise(total)}
        </span>
      </p>
    </section>
  );

  return (
    <>
      <div className="grid grid-cols-2">
        {side("Owes", owes, "text-owes")}
        {side("Is owed", owed, "text-owed")}
      </div>
      {settled.length > 0 && (
        <p className="mt-4 text-soft">
          Settled: {settled.map((m) => m.name + (m.user_id === meId ? " (you)" : "")).join(", ")}
        </p>
      )}
    </>
  );
}
