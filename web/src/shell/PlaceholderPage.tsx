/**
 * A route that exists so the shell has somewhere to point, whose screen ships in
 * a later package (plan 07 §3.1).
 *
 * The shell's nav is built from a table of real destinations; a link to a route
 * that does not exist yet is a 404 in the rail on day one. These placeholders are
 * the minimum that keeps navigation honest, and each names the package that will
 * replace it so nobody wonders whether it is finished.
 */
export function PlaceholderPage({ title, owner }: { title: string; owner: string }) {
  return (
    <div className="mx-auto w-full max-w-2xl px-6 py-10">
      <h2 className="text-title-sm font-semibold tracking-tight">{title}</h2>
      <p className="mt-2 text-body-sm text-muted">Skeleton only — this screen lands in {owner}.</p>
    </div>
  );
}
