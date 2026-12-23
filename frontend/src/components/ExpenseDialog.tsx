import { type FormEvent, useState } from "react";
import type { Group, SplitType } from "../lib/api";
import { useMoneyAction } from "../lib/hooks";
import { formatPaise, parseHundredths } from "../lib/money";
import { Dialog, ErrorNote, Field, FormButtons } from "./ui";

const SPLITS: { value: SplitType; label: string }[] = [
  { value: "equal", label: "Equally" },
  { value: "exact", label: "By amount" },
  { value: "percentage", label: "By percentage" },
];

export function ExpenseDialog({
  group,
  meId,
  onClose,
  onSaved,
}: {
  group: Group;
  meId: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [description, setDescription] = useState("");
  const [amount, setAmount] = useState("");
  const [paidBy, setPaidBy] = useState(meId);
  const [split, setSplit] = useState<SplitType>("equal");
  const [included, setIncluded] = useState(new Set(group.members.map((m) => m.user_id)));
  const [values, setValues] = useState<Record<string, string>>({});
  const { busy, error, fail, send } = useMoneyAction();

  const total = parseHundredths(amount);
  const entered = group.members
    .map((m) => ({ user_id: m.user_id, text: values[m.user_id]?.trim() ?? "" }))
    .filter(({ text }) => text !== "" && parseHundredths(text) !== 0);
  const sum = entered.reduce((s, { text }) => s + (parseHundredths(text) ?? 0), 0);
  const target = split === "percentage" ? 10000 : (total ?? 0);
  const show = (n: number) => (split === "percentage" ? `${n / 100}%` : formatPaise(n));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!total) return fail("Enter an amount such as 250 or 99.50.");
    let shares: object[];
    if (split === "equal") {
      shares = [...included].map((user_id) => ({ user_id }));
      if (shares.length === 0) return fail("Choose at least one person to split with.");
    } else {
      if (entered.some(({ text }) => parseHundredths(text) === null))
        return fail("Each share must be a number with at most two decimals.");
      if (sum !== target) return fail(`The shares must add up to ${show(target)}.`);
      shares = entered.map(({ user_id, text }) =>
        split === "exact"
          ? { user_id, amount_paise: parseHundredths(text) }
          : { user_id, percentage: text },
      );
    }
    void send(
      `/groups/${group.id}/expenses`,
      { description, amount_paise: total, paid_by: paidBy, split_type: split, shares },
      onSaved,
    );
  };

  return (
    <Dialog title="Add expense" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <Field label="What was it for?">
          {(id) => (
            <input
              id={id}
              className="field"
              required
              maxLength={200}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          )}
        </Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="Amount in ₹">
            {(id) => (
              <input
                id={id}
                className="field"
                required
                inputMode="decimal"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            )}
          </Field>
          <Field label="Paid by">
            {(id) => (
              <select
                id={id}
                className="field"
                value={paidBy}
                onChange={(e) => setPaidBy(e.target.value)}
              >
                {group.members.map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.user_id === meId ? "You" : m.name}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
        <fieldset>
          <legend className="mb-1 font-semibold">Split</legend>
          <div className="grid grid-cols-3 border border-soft">
            {SPLITS.map(({ value, label }) => (
              <label
                key={value}
                className="flex min-h-11 cursor-pointer items-center justify-center px-1 text-center has-checked:bg-ink has-checked:text-white has-focus-visible:outline-2 has-focus-visible:outline-offset-2"
              >
                <input
                  type="radio"
                  name="split"
                  className="sr-only"
                  checked={split === value}
                  onChange={() => {
                    setSplit(value);
                    setValues({});
                  }}
                />
                {label}
              </label>
            ))}
          </div>
          <ul className="mt-2 max-h-56 overflow-y-auto">
            {group.members.map((m) => (
              <li key={m.user_id} className="border-b border-rule last:border-0">
                <label className="flex min-h-11 items-center justify-between gap-3">
                  <span>{m.user_id === meId ? "You" : m.name}</span>
                  {split === "equal" ? (
                    <input
                      type="checkbox"
                      className="size-5 accent-ink"
                      checked={included.has(m.user_id)}
                      onChange={(e) => {
                        const next = new Set(included);
                        if (e.target.checked) next.add(m.user_id);
                        else next.delete(m.user_id);
                        setIncluded(next);
                      }}
                    />
                  ) : (
                    <span className="flex items-center gap-2">
                      {split === "exact" && "₹"}
                      <input
                        className="field w-28 text-right"
                        inputMode="decimal"
                        value={values[m.user_id] ?? ""}
                        onChange={(e) => setValues({ ...values, [m.user_id]: e.target.value })}
                      />
                      {split === "percentage" && "%"}
                    </span>
                  )}
                </label>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-sm text-soft">
            {split !== "equal"
              ? `${show(sum)} of ${show(target)} assigned`
              : total && included.size > 0
                ? total % included.size === 0
                  ? `${formatPaise(total / included.size)} each`
                  : `${formatPaise(Math.floor(total / included.size))} each, and some people pay 1 paisa more so the total is exact.`
                : "Tick everyone who shares this."}
          </p>
        </fieldset>
        <ErrorNote>{error}</ErrorNote>
        <FormButtons busy={busy} label="Add expense" onCancel={onClose} />
      </form>
    </Dialog>
  );
}
