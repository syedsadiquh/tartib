/**
 * Join class names, dropping falsy values.
 *
 * No de-duplication: Tailwind's output depends on source order, and every
 * component here writes its variant classes before the caller's `className`, so
 * "last one wins" is the behaviour callers expect. Pulling in a merge library
 * would also mean a dependency the plan never asked for.
 */
export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}
