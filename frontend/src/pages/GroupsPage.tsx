import { type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { ErrorNote, Field, Loading } from "../components/ui";
import { api, type Group, type GroupSummary } from "../lib/api";
import { useAction, useResource } from "../lib/hooks";
import { formatPaise } from "../lib/money";

function OneFieldForm({
  path,
  name,
  label,
  button,
}: {
  path: string;
  name: string;
  label: string;
  button: string;
}) {
  const navigate = useNavigate();
  const { busy, error, run } = useAction();
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget));
    void run(async () => {
      const group = await api.post<Group>(path, body);
      await navigate(`/groups/${group.id}`);
    });
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <Field label={label}>
        {(id) => (
          <div className="flex gap-2">
            <input
              id={id}
              name={name}
              className="field min-w-0"
              required
              maxLength={80}
              autoComplete="off"
            />
            <button className="button shrink-0" disabled={busy}>
              {button}
            </button>
          </div>
        )}
      </Field>
      <ErrorNote>{error}</ErrorNote>
    </form>
  );
}

function Balance({ paise }: { paise: number }) {
  if (paise === 0) return <span className="text-soft">Settled</span>;
  return (
    <span className="text-right">
      <span className="block text-sm text-soft">{paise < 0 ? "You owe" : "You are owed"}</span>
      <span className={`text-lg font-bold ${paise < 0 ? "text-owes" : "text-owed"}`}>
        {formatPaise(Math.abs(paise))}
      </span>
    </span>
  );
}

export function GroupsPage() {
  const { data: groups, error } = useResource<GroupSummary[]>("/groups");
  if (!groups) return <Loading error={error} />;
  return (
    <div className="grid gap-8 md:grid-cols-[3fr_2fr]">
      <div>
        <h1 className="mb-4">Your groups</h1>
        <div className="sheet py-1">
          {groups.length === 0 && (
            <p className="py-4">
              No groups yet. Create one, or ask a friend for their group's invite code.
            </p>
          )}
          <ul>
            {groups.map((g) => (
              <li key={g.id} className="border-b border-rule last:border-0">
                <Link
                  to={`/groups/${g.id}`}
                  className="flex min-h-16 items-center justify-between gap-4 py-2 hover:underline"
                >
                  <span className="min-w-0">
                    <span className="block truncate text-lg font-semibold">{g.name}</span>
                    <span className="text-sm text-soft">
                      {g.member_count} {g.member_count === 1 ? "member" : "members"}
                    </span>
                  </span>
                  <Balance paise={g.my_balance_paise} />
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </div>
      <div className="space-y-8 md:pt-14">
        <OneFieldForm path="/groups" name="name" label="Start a group" button="Create" />
        <OneFieldForm path="/groups/join" name="invite_code" label="Join with a code" button="Join" />
      </div>
    </div>
  );
}
