import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "./schema";

/**
 * The typed API client (WEB-04, D-53).
 *
 * The generated schema already carries the `/api/v1/...` prefix, so the client's
 * base is the same-origin root: `baseUrl: "/"` plus a schema path produces one
 * prefix, not two. The Next.js rewrite proxies `/api/*` to the API process.
 */

/** The API's stable error envelope (`backend/src/scheduler/api/errors.py`). */
export type ApiErrorBody = {
  error: { code: string; message: string; details?: unknown };
};

/**
 * Every failed request becomes this. Callers switch on `code` (stable, defined
 * in the plans), never on the human-readable message.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, details: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  get isUnauthorized(): boolean {
    return this.status === 401;
  }

  /** A network failure or a body that was not the envelope we expect. */
  static fromResponse(status: number, body: unknown): ApiError {
    const envelope = body as Partial<ApiErrorBody> | null;
    const error = envelope?.error;

    if (error && typeof error.code === "string" && typeof error.message === "string") {
      return new ApiError(status, error.code, error.message, error.details ?? null);
    }

    return new ApiError(
      status,
      "UNEXPECTED_RESPONSE",
      `The server answered ${status} without an error body.`,
      body,
    );
  }
}

/** Marks a request as ours; the API rejects cross-site form posts without it. */
export const REQUESTED_WITH_HEADER = "X-Requested-With";
export const REQUESTED_WITH_VALUE = "tartib";
export const IDEMPOTENCY_HEADER = "Idempotency-Key";

const MUTATING = new Set(["POST", "PUT", "PATCH", "DELETE"]);

/** Auth routes must not bounce to `/login` — they are how you get there. */
const AUTH_PREFIX = "/api/v1/auth/";

export function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  // Non-secure contexts (plain http on a LAN address) have no randomUUID.
  return `idem-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/**
 * Send the user to sign in, remembering where they were. Kept as a function so
 * tests can observe it instead of navigating jsdom.
 */
export function redirectToLogin(pathname: string, search = ""): void {
  if (typeof window === "undefined") return;
  const next = encodeURIComponent(`${pathname}${search}`);
  window.location.assign(`/login?next=${next}`);
}

function shouldRedirect(response: Response, requestUrl: string): boolean {
  if (response.status !== 401) return false;
  if (requestUrl.includes(AUTH_PREFIX)) return false;
  if (typeof window === "undefined") return false;
  return !window.location.pathname.startsWith("/login");
}

export type ClientOptions = {
  /** Same-origin root by default; tests need an absolute one to build a Request. */
  baseUrl?: string;
  /** Injected in tests; defaults to the global fetch. */
  fetch?: (input: Request) => Promise<Response>;
  /** Injected in tests; defaults to `redirectToLogin`. */
  onUnauthorized?: (pathname: string, search: string) => void;
};

/**
 * Build the middleware chain. Separated from the client so a test can exercise
 * it without a real socket.
 */
export function apiMiddleware(options: ClientOptions = {}): Middleware {
  return {
    async onRequest({ request }) {
      const headers = request.headers;
      if (!headers.has(REQUESTED_WITH_HEADER)) {
        headers.set(REQUESTED_WITH_HEADER, REQUESTED_WITH_VALUE);
      }
      if (MUTATING.has(request.method.toUpperCase()) && !headers.has(IDEMPOTENCY_HEADER)) {
        headers.set(IDEMPOTENCY_HEADER, newIdempotencyKey());
      }
      return request;
    },

    async onResponse({ request, response }) {
      if (!response.ok) {
        if (shouldRedirect(response, request.url)) {
          const redirect = options.onUnauthorized ?? redirectToLogin;
          redirect(window.location.pathname, window.location.search);
        }

        // Clone before reading: the caller (or a retry) may still want the body,
        // and a consumed body throws on the next read.
        let body: unknown = null;
        try {
          body = await response.clone().json();
        } catch {
          body = null;
        }

        // Throwing is the contract: a query's `error` and a mutation's `onError`
        // are where an ApiError belongs. Returning `{ error }` would let a caller
        // ignore a failed write, which for this app means a dropped task.
        throw ApiError.fromResponse(response.status, body);
      }

      return response;
    },
  };
}

/**
 * Where the client points when no base is given.
 *
 * In a browser the page origin is used, which is the same request as a relative
 * path but absolute — and absolute is required: `new Request("/api/v1/today")`
 * throws in every environment that lacks a page to resolve against (Node, jsdom),
 * which is exactly where the hook tests run. During SSR the relative root is
 * returned, and nothing fetches there anyway.
 */
function defaultBaseUrl(): string {
  return typeof window !== "undefined" && window.location.origin ? window.location.origin : "/";
}

export function createApiClient(options: ClientOptions = {}) {
  const client = createClient<paths>({
    baseUrl: options.baseUrl ?? defaultBaseUrl(),
    // Resolve the global at call time, not at import time: MSW (and any other
    // test-time fetch patch) replaces `globalThis.fetch` after this module is
    // imported, and a captured reference would keep talking to the real network.
    fetch: options.fetch ?? ((input: Request) => globalThis.fetch(input)),
  });
  // `use()` returns void, so the client is registered then returned.
  client.use(apiMiddleware(options));
  return client;
}

/** The app's client. Tests build their own with `createApiClient`. */
export const api = createApiClient();
