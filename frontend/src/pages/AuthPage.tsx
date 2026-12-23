import { type FormEvent, useState } from "react";
import { ErrorNote, Field } from "../components/ui";
import { api, session } from "../lib/api";
import { useAction } from "../lib/hooks";

export function AuthPage({ onSignedIn }: { onSignedIn: () => void }) {
  const [isNew, setIsNew] = useState(false);
  const { busy, error, run } = useAction();

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget));
    void run(async () => {
      const path = isNew ? "/auth/register" : "/auth/login";
      const { access_token } = await api.post<{ access_token: string }>(path, body);
      session.start(access_token);
      onSignedIn();
    });
  };

  return (
    <main className="mx-auto grid min-h-dvh max-w-5xl content-center gap-10 px-4 py-10 md:grid-cols-2 md:gap-16">
      <div>
        <p className="text-xl font-bold">SplitLedger</p>
        <h1 className="mt-6 max-w-[14ch] text-5xl font-extrabold">Who owes whom, to the paisa</h1>
        <p className="mt-4 max-w-md text-lg text-soft">
          Add what your hostel, club or trip spends. SplitLedger keeps the books balanced and
          works out a short list of payments that settles everyone.
        </p>
      </div>
      <form onSubmit={submit} className="sheet space-y-4 self-center">
        <h2 className="text-2xl">{isNew ? "Create account" : "Log in"}</h2>
        {isNew && (
          <Field label="Name" hint="The name your group will see.">
            {(id) => (
              <input
                id={id}
                name="name"
                className="field"
                autoComplete="name"
                required
                maxLength={80}
              />
            )}
          </Field>
        )}
        <Field label="Email">
          {(id) => (
            <input
              id={id}
              name="email"
              type="email"
              className="field"
              autoComplete="email"
              required
            />
          )}
        </Field>
        <Field label="Password" hint={isNew ? "At least 10 characters." : undefined}>
          {(id) => (
            <input
              id={id}
              name="password"
              type="password"
              className="field"
              autoComplete={isNew ? "new-password" : "current-password"}
              minLength={isNew ? 10 : undefined}
              required
            />
          )}
        </Field>
        <ErrorNote>{error}</ErrorNote>
        <button className="button w-full" disabled={busy}>
          {isNew ? "Create account" : "Log in"}
        </button>
        <button
          type="button"
          className="min-h-11 cursor-pointer underline underline-offset-4"
          onClick={() => setIsNew(!isNew)}
        >
          {isNew ? "I already have an account" : "Create a new account"}
        </button>
      </form>
    </main>
  );
}
