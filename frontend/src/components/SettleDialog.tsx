import { type FormEvent, useState } from "react";
import type { Group, Payment } from "../lib/api";
import { useMoneyAction } from "../lib/hooks";
import { formatPaise, parseHundredths } from "../lib/money";
import { Dialog, ErrorNote, Field, FormButtons } from "./ui";

export function SettleDialog({
  group,
  payment,
  canUseWallet,
  nameOf,
  onClose,
  onSaved,
}: {
  group: Group;
  payment: Payment;
  canUseWallet: boolean;
  nameOf: (userId: string) => string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [amount, setAmount] = useState(String(payment.amount_paise / 100));
  const [method, setMethod] = useState("outside");
  const { busy, error, fail, send } = useMoneyAction();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const paise = parseHundredths(amount);
    if (!paise) return fail("Enter an amount such as 250 or 99.50.");
    void send(
      `/groups/${group.id}/settlements`,
      { ...payment, amount_paise: paise, method },
      onSaved,
    );
  };

  return (
    <Dialog title="Record payment" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <p>
          From {nameOf(payment.from_user_id).replace(/^You$/, "you")} to{" "}
          {nameOf(payment.to_user_id).replace(/^You$/, "you")}
        </p>
        <Field
          label="Amount in ₹"
          hint={`${formatPaise(payment.amount_paise)} settles this payment in full.`}
        >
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
        {canUseWallet ? (
          <Field label="How">
            {(id) => (
              <select
                id={id}
                className="field"
                value={method}
                onChange={(e) => setMethod(e.target.value)}
              >
                <option value="outside">Already paid by UPI or cash</option>
                <option value="wallet">Pay from demo wallet</option>
              </select>
            )}
          </Field>
        ) : (
          <p className="text-soft">
            This records a UPI or cash payment that has already been made. It does not send money.
          </p>
        )}
        <ErrorNote>{error}</ErrorNote>
        <FormButtons busy={busy} label="Record payment" onCancel={onClose} />
      </form>
    </Dialog>
  );
}
