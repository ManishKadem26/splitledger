import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Page } from "./api";

const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : "Something went wrong.";

/** Load a resource, and load it again whenever reload() is called. */
export function useResource<T>(path: string) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string>();
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let current = true; // ignore an answer that arrives after we moved on
    api
      .get<T>(path)
      .then((result) => {
        if (!current) return;
        setData(result);
        setError(undefined);
      })
      .catch((e: unknown) => current && setError(messageOf(e)));
    return () => {
      current = false;
    };
  }, [path, version]);

  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { data, error, reload };
}

/** A list with a "show more" button. Reloading starts again from the first page. */
export function usePages<T extends { id: string | number }>(path: string) {
  const first = useResource<Page<T>>(path);
  const [more, setMore] = useState<{ after: Page<T>; items: T[]; next: number | null }>();
  const extra = more && more.after === first.data ? more : undefined;
  const next = extra ? extra.next : (first.data?.next_cursor ?? null);

  const loadMore = async () => {
    if (!first.data || next === null) return;
    const page = await api.get<Page<T>>(`${path}?cursor=${next}`);
    setMore({
      after: first.data,
      items: [...(extra?.items ?? []), ...page.items],
      next: page.next_cursor,
    });
  };
  return {
    items: first.data && [...first.data.items, ...(extra?.items ?? [])],
    hasMore: next !== null,
    error: first.error,
    loadMore,
    reload: first.reload,
  };
}

/** Run a form action, tracking whether it is busy and what went wrong. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run, fail: setError };
}

/**
 * Like useAction, for operations that move money. Pressing the button again after an
 * error resends the same key, unless the user changed something: then it is a new
 * operation and gets a new key.
 */
export function useMoneyAction() {
  const action = useAction();
  const last = useRef<{ request: string; key: string }>(undefined);
  const send = (path: string, body: unknown, onDone: () => void) =>
    action.run(async () => {
      const request = JSON.stringify([path, body]);
      if (last.current?.request !== request) {
        last.current = { request, key: newKey() };
      }
      await api.postMoney(path, body, last.current.key);
      last.current = undefined;
      onDone();
    });
  return { busy: action.busy, error: action.error, fail: action.fail, send };
}

/** crypto.randomUUID() needs HTTPS. getRandomValues() also works on a plain-HTTP LAN address. */
function newKey(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}
