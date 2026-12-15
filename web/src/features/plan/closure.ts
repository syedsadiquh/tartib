import type { PlanChange } from "@/api/hooks/usePlanActions";

/**
 * The requires closure (WEB-20): unchecking a change also unchecks every
 * change that (transitively) requires it — accepting a dependent without
 * its prerequisite would apply a plan the engine never proposed.
 */
export function uncheckWithDependents(
  changes: Pick<PlanChange, "id" | "requires">[],
  unchecked: ReadonlySet<string>,
  id: string,
): Set<string> {
  const next = new Set(unchecked);
  next.add(id);
  let grew = true;
  while (grew) {
    grew = false;
    for (const change of changes) {
      if (!next.has(change.id) && change.requires.some((req) => next.has(req))) {
        next.add(change.id);
        grew = true;
      }
    }
  }
  return next;
}

/** How many extra changes unchecking `id` would pull down with it. */
export function dependentCount(
  changes: Pick<PlanChange, "id" | "requires">[],
  unchecked: ReadonlySet<string>,
  id: string,
): number {
  return uncheckWithDependents(changes, unchecked, id).size - unchecked.size - 1;
}
