import { ApiError } from "./client";

/**
 * openapi-fetch hands back `{ data, error, response }`; our middleware throws on
 * every non-ok response, so in practice `error` never arrives here. The guard is
 * for the remaining case — a 204 or a body-less 200 — where `data` is undefined
 * and returning it silently would push `undefined` into a query's cache.
 */
export function unwrap<T>(result: { data?: T; response: Response }, what: string): T {
  if (result.data === undefined) {
    throw new ApiError(
      result.response.status,
      "EMPTY_RESPONSE",
      `${what} returned no body (HTTP ${result.response.status}).`,
    );
  }
  return result.data;
}
