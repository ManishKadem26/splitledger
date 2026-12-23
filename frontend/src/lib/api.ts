export interface Me {
  id: string;
  email: string;
  name: string;
  demo_wallet_enabled: boolean;
}
export interface GroupSummary {
  id: string;
  name: string;
  member_count: number;
  my_balance_paise: number;
}
export interface Member {
  user_id: string;
  name: string;
  balance_paise: number;
}
export interface Payment {
  from_user_id: string;
  to_user_id: string;
  amount_paise: number;
}
export interface Group {
  id: string;
  name: string;
  invite_code: string;
  members: Member[];
  suggested_payments: Payment[];
}
export type SplitType = "equal" | "exact" | "percentage";
export interface Entry {
  id: string;
  kind: "expense" | "settlement" | "reversal";
  description: string;
  created_by: string;
  created_at: string;
  total_paise: number;
  paid_by: string | null;
  split_type: SplitType | null;
  lines: { user_id: string; amount_paise: number }[];
  reversed_by_entry_id: string | null;
  can_reverse: boolean;
}
export interface AuditItem {
  id: number;
  at: string;
  actor_name: string;
  action: string;
  request_id: string;
  details: Record<string, unknown>;
}
export interface WalletLine {
  id: number;
  description: string;
  amount_paise: number;
  created_at: string;
}
export interface Page<T> {
  items: T[];
  next_cursor: number | null;
}

/** An error whose message can be shown to the user as it is. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

// sessionStorage: the token goes away with the tab, which suits shared hostel computers.
// Scripts can read it, so nginx sends a strict Content-Security-Policy.
const TOKEN = "splitledger.token";
export const session = {
  token: () => sessionStorage.getItem(TOKEN),
  start: (token: string) => sessionStorage.setItem(TOKEN, token),
  end: () => sessionStorage.removeItem(TOKEN),
};

async function request<T>(method: string, path: string, body?: unknown, key?: string): Promise<T> {
  const headers: Record<string, string> = {};
  const token = session.token();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("Could not reach the server. Check your connection and try again.", 0);
  }
  if (response.ok) return (await response.json()) as T;

  if (response.status === 401 && token) {
    session.end();
    window.location.assign("/");
  }
  if (response.status === 429) {
    throw new ApiError("Too many attempts. Wait a minute, then try again.", 429);
  }
  const problem = (await response.json().catch(() => null)) as {
    detail?: string;
    errors?: { field: string; message: string }[];
  } | null;
  const field = problem?.errors?.[0];
  throw new ApiError(
    field
      ? `${field.field || "Form"}: ${field.message}`
      : (problem?.detail ?? "The server had a problem. Try again in a minute."),
    response.status,
  );
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),

  /**
   * Send a money operation. When there is no clear answer (connection lost, server
   * busy) it is resent with the same key, so the server can never apply it twice.
   */
  async postMoney(path: string, body: unknown, key: string): Promise<void> {
    for (let attempt = 0; ; attempt++) {
      try {
        await request("POST", path, body, key);
        return;
      } catch (error) {
        const unclear = error instanceof ApiError && [0, 502, 503, 504].includes(error.status);
        if (!unclear || attempt === 2) throw error;
        await wait(500 * 2 ** attempt);
      }
    }
  },
};
