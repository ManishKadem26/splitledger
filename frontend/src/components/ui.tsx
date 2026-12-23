import { type ReactNode, useEffect, useId, useRef } from "react";

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: (id: string) => ReactNode;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1 block font-semibold">
        {label}
      </label>
      {children(id)}
      {hint && <p className="mt-1 text-sm text-soft">{hint}</p>}
    </div>
  );
}

export function ErrorNote({ children }: { children?: string }) {
  if (!children) return null;
  return (
    <p role="alert" className="border-l-4 border-owes bg-[#fbeaec] px-3 py-2 text-owes">
      {children}
    </p>
  );
}

export function Loading({ error }: { error?: string }) {
  return error ? <ErrorNote>{error}</ErrorNote> : <p className="py-8 text-soft">Loading…</p>;
}

/** A modal dialog. Mount it to open it. Escape and focus are handled by the browser. */
export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <h2 id={titleId} className="mb-5 text-2xl">
        {title}
      </h2>
      {children}
    </dialog>
  );
}

export function FormButtons({
  busy,
  label,
  onCancel,
}: {
  busy: boolean;
  label: string;
  onCancel: () => void;
}) {
  return (
    <div className="flex justify-end gap-3 pt-2">
      <button type="button" className="button button-plain" onClick={onCancel}>
        Cancel
      </button>
      <button className="button" disabled={busy}>
        {busy ? "Saving…" : label}
      </button>
    </div>
  );
}

const dateFormat = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  hour: "numeric",
  minute: "2-digit",
});
export const formatDate = (iso: string) => dateFormat.format(new Date(iso));
