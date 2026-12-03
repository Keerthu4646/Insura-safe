import { createApi, fetchBaseQuery, type BaseQueryFn, type FetchArgs, type FetchBaseQueryError } from "@reduxjs/toolkit/query/react";
import { createSlice, type PayloadAction } from "@reduxjs/toolkit";

/* ---------------------------------------------------------------- auth state (token kept in memory only) */
export interface SessionUser {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  roles: string[];
  user_type: string;
}
interface AuthState {
  token: string | null;
  user: SessionUser | null;
}
const authSlice = createSlice({
  name: "auth",
  initialState: { token: null, user: null } as AuthState,
  reducers: {
    setSession: (s, a: PayloadAction<{ token: string; user?: SessionUser }>) => {
      s.token = a.payload.token;
      if (a.payload.user) s.user = a.payload.user;
    },
    clearSession: (s) => {
      s.token = null;
      s.user = null;
    },
  },
});
export const { setSession, clearSession } = authSlice.actions;
export const authReducer = authSlice.reducer;

/* ---------------------------------------------------------------- problem details */
export interface Problem {
  title: string;
  status: number;
  detail?: string;
  code: string;
  errors?: { field: string; message: string }[];
}
export function problemMessage(err: unknown): string {
  const e = err as { data?: Problem; status?: number | string };
  if (e?.data && typeof e.data === "object") {
    const p = e.data;
    const fields = p.errors?.length ? ` (${p.errors.map((x) => `${x.field}: ${x.message}`).join("; ")})` : "";
    return `${p.detail || p.title}${fields}`;
  }
  return typeof e?.status === "string" ? `Network error: ${e.status}` : "Something went wrong";
}

/* ---------------------------------------------------------------- base query with silent refresh */
const raw = fetchBaseQuery({
  baseUrl: "",
  credentials: "include",
  prepareHeaders: (headers, { getState }) => {
    const token = (getState() as { auth: AuthState }).auth.token;
    if (token) headers.set("Authorization", `Bearer ${token}`);
    return headers;
  },
});

/** Single in-flight refresh shared by all callers (avoids refresh-token reuse detection on parallel 401s). */
let refreshing: Promise<{ access_token?: string; user?: SessionUser } | null> | null = null;
export function refreshSession(): Promise<{ access_token?: string; user?: SessionUser } | null> {
  if (!refreshing) {
    refreshing = fetch("/v1/auth/refresh", { method: "POST", credentials: "include" })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null)
      .finally(() => setTimeout(() => { refreshing = null; }, 1000));
  }
  return refreshing;
}

const baseQuery: BaseQueryFn<string | FetchArgs, unknown, FetchBaseQueryError> = async (args, api, extra) => {
  let result = await raw(args, api, extra);
  const url = typeof args === "string" ? args : args.url;
  if (result.error?.status === 401 && !url.startsWith("/v1/auth/")) {
    const data = await refreshSession();
    if (data?.access_token) {
      api.dispatch(setSession({ token: data.access_token, user: data.user }));
      result = await raw(args, api, extra);
    } else {
      api.dispatch(clearSession());
    }
  }
  return result;
};

export interface MutateArgs {
  url: string;
  method?: "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  idempotent?: boolean;
  ifMatch?: string;
}

/* Generic RTK Query API: every GET is cached under the "Data" tag and every mutation invalidates it. */
export const api = createApi({
  reducerPath: "api",
  baseQuery,
  tagTypes: ["Data"],
  endpoints: (b) => ({
    get: b.query<any, string>({ query: (url) => url, providesTags: ["Data"] }),
    mutate: b.mutation<any, MutateArgs>({
      query: ({ url, method = "POST", body, idempotent, ifMatch }) => {
        const headers: Record<string, string> = {};
        if (idempotent) headers["Idempotency-Key"] = crypto.randomUUID();
        if (ifMatch) headers["If-Match"] = ifMatch;
        return { url, method, body, headers };
      },
      invalidatesTags: ["Data"],
    }),
  }),
});
export const { useGetQuery, useMutateMutation, useLazyGetQuery } = api;

/* ---------------------------------------------------------------- helpers */
export const money = (m?: { amount: string; currency: string } | null) =>
  m ? new Intl.NumberFormat("en-IN", { style: "currency", currency: m.currency || "INR", maximumFractionDigits: 2 }).format(Number(m.amount)) : "-";

export const amount = (value: string | number | undefined, currency = "INR") =>
  value === undefined ? "-" : new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: 2 }).format(Number(value));

export async function openDocument(token: string | null, docId: string, version?: number) {
  const r = await fetch(`/v1/documents/${docId}/download?mode=json${version ? `&version=${version}` : ""}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    credentials: "include",
  });
  if (r.ok) window.open((await r.json()).url, "_blank", "noopener");
}

export const STAFF_ROLES = ["SUPPORT", "UNDERWRITER", "CLAIMS_ADJUSTER", "CLAIMS_MANAGER", "PRICING_ANALYST", "ACTUARY", "FINANCE", "ANALYST", "MARKETING", "COMPLIANCE", "AUDITOR", "AI_OWNER", "ADMIN", "SUPER_ADMIN", "AGENT"];
export const isStaff = (u: SessionUser | null) => !!u && u.roles.some((r) => STAFF_ROLES.includes(r));
export const hasRole = (u: SessionUser | null, ...roles: string[]) => !!u && u.roles.some((r) => roles.includes(r));
