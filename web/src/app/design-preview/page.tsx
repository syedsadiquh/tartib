import { notFound } from "next/navigation";
import { BLOCK_KINDS, BLOCK_STYLES, PINNED } from "@/design/blockStyles";
import { Toaster } from "@/design/components";
import { BASE_TOKENS, DERIVED_TOKENS, RADII, THEMES, TYPE_SCALE } from "@/design/tokens";
import { ComponentsShowcase } from "./ComponentsShowcase";

/**
 * Design system preview (WEB-01). Dev-only: it exists so a reviewer can see the
 * tokens, the type scale and every block kind in both themes on one page, and it
 * 404s in a production build. Served at `/__design` through a dev-only rewrite —
 * the App Router treats a `_`-prefixed folder as private, so the route itself is
 * `design-preview` (D-98).
 */

const TYPE_CLASS: Record<string, string> = {
  "headline-lg": "text-headline-lg font-sans",
  "headline-md": "text-headline-md font-sans",
  "title-sm": "text-title-sm font-sans",
  "body-md": "text-body-md font-sans",
  "body-sm": "text-body-sm font-sans",
  "label-lg": "text-label-lg font-sans",
  "label-sm": "text-label-sm font-sans uppercase",
  "mono-lg": "text-mono-lg font-mono tabular-nums",
  "mono-md": "text-mono-md font-mono tabular-nums",
  "mono-sm": "text-mono-sm font-mono tabular-nums",
};

const RADIUS_CLASS: Record<string, string> = {
  sm: "rounded-sm",
  control: "rounded-control",
  card: "rounded-card",
  panel: "rounded-panel",
  full: "rounded-full",
};

function Swatches({ tokens, label }: { tokens: readonly string[]; label: string }) {
  return (
    <div className="mt-4">
      <h3 className="text-label-sm font-semibold uppercase tracking-wide text-[var(--muted)]">
        {label}
      </h3>
      <ul className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
        {tokens.map((token) => (
          <li
            key={token}
            data-testid="swatch"
            data-token={token}
            className="flex items-center gap-2"
          >
            <span
              aria-hidden
              className="size-8 shrink-0 rounded-sm border border-[var(--hairline)]"
              style={{ background: `var(--${token})` }}
            />
            <code className="text-mono-sm font-mono text-[var(--muted)]">--{token}</code>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ThemePanel({ theme }: { theme: (typeof THEMES)[number] }) {
  return (
    <section
      data-theme={theme}
      data-testid={`panel-${theme}`}
      className="rounded-panel border border-[var(--hairline)] p-6"
      style={{ background: "var(--canvas)", color: "var(--ink)" }}
    >
      <h2 className="text-headline-lg font-sans capitalize">{theme}</h2>
      <p className="mt-1 text-body-sm font-sans text-[var(--muted)]">
        {theme === "dark" ? "Primary experience" : "Inverted set, same tokens"}
      </p>

      <Swatches tokens={BASE_TOKENS} label={`Base tokens (${BASE_TOKENS.length})`} />
      <Swatches tokens={DERIVED_TOKENS} label="Derived / mapped" />

      <div className="mt-6">
        <h3 className="text-label-sm font-semibold uppercase tracking-wide text-[var(--muted)]">
          Type scale (10 levels)
        </h3>
        <ul className="mt-2 space-y-2">
          {TYPE_SCALE.map((level) => (
            <li
              key={level.name}
              data-testid="type-level"
              className="flex flex-wrap items-baseline gap-3"
            >
              <code className="w-28 shrink-0 text-mono-sm font-mono text-[var(--muted)]">
                {level.name}
              </code>
              <span className={TYPE_CLASS[level.name]}>{level.sample}</span>
              <span className="text-mono-sm font-mono text-[var(--muted)]">
                {level.size} · {level.weight} · {level.tracking}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div className="mt-6">
        <h3 className="text-label-sm font-semibold uppercase tracking-wide text-[var(--muted)]">
          Radii (squircle)
        </h3>
        <ul className="mt-2 flex flex-wrap gap-3">
          {RADII.map((radius) => (
            <li key={radius.name} className="text-center">
              <div
                data-testid="radius"
                className={`h-12 w-20 border border-[var(--hairline)] bg-[var(--surface-2)] ${RADIUS_CLASS[radius.name]}`}
              />
              <span className="mt-1 block text-mono-sm font-mono text-[var(--muted)]">
                {radius.name} · {radius.value}
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div className="mt-6">
        <h3 className="text-label-sm font-semibold uppercase tracking-wide text-[var(--muted)]">
          Block styles — colour is never the only signal
        </h3>
        <ul className="mt-2 space-y-2">
          {BLOCK_KINDS.map((kind) => {
            const style = BLOCK_STYLES[kind];
            const Icon = style.icon;
            return (
              <li
                key={kind}
                data-testid="block-kind"
                className="flex items-center gap-3 rounded-card border border-[var(--hairline)] p-3"
                style={{
                  background: `var(${style.bgVar})`,
                  borderLeft: `3px solid var(${style.colorVar})`,
                }}
              >
                <Icon aria-hidden className="size-4" style={{ color: `var(${style.colorVar})` }} />
                <span className="text-title-sm font-sans">{style.label}</span>
                {style.subtitle ? (
                  <span className="text-mono-sm font-mono text-[var(--muted)]">
                    {style.subtitle}
                  </span>
                ) : null}
                {style.readOnly ? (
                  <span className="text-label-sm font-semibold uppercase text-[var(--muted)]">
                    read-only
                  </span>
                ) : null}
              </li>
            );
          })}
          <li
            data-testid="block-kind-pinned"
            className="flex items-center gap-3 rounded-card border border-[var(--hairline)] p-3"
            style={{ background: "var(--task-bg)" }}
          >
            <PINNED.icon
              aria-hidden
              className="size-4"
              style={{ color: `var(${PINNED.colorVar})` }}
            />
            <span className="text-title-sm font-sans">Pinned block</span>
          </li>
        </ul>
      </div>

      <ComponentsShowcase />
    </section>
  );
}

export default function DesignPreviewPage() {
  if (process.env.NODE_ENV === "production") notFound();

  return (
    <main className="mx-auto w-full max-w-5xl space-y-6 px-6 py-10">
      <header>
        <h1 className="text-headline-lg font-sans">Design system</h1>
        <p className="mt-1 text-body-md font-sans text-[var(--muted)]">
          Tokens transcribed from the Figma sheet (D-96). Dev-only — this route 404s in production.
        </p>
      </header>
      {THEMES.map((theme) => (
        <ThemePanel key={theme} theme={theme} />
      ))}
      <Toaster />
    </main>
  );
}
