"use client";

import { useId, useMemo, useRef, useState } from "react";
import { cn } from "@/lib/cn";

/**
 * Combobox — a searchable pick from a long list (a calendar, a task title to
 * link, a timezone). Where `Select` is for a closed set of a dozen options, this
 * is for the ones the user must type to find.
 *
 * The list is rendered inline rather than portalled: a combobox always sits in
 * flow under its input, and keeping it in the tree means it inherits the theme
 * of whatever surface opened it, with no container prop to thread.
 *
 * Keyboard contract: Down/Up move the highlight, Enter picks it, Escape closes
 * and restores the selected label, Tab closes without picking.
 */

export type ComboboxOption = {
  value: string;
  label: string;
  /** Right-aligned second column, e.g. the calendar an entry belongs to. */
  hint?: string;
};

export type ComboboxProps = {
  value: string;
  onValueChange: (value: string) => void;
  items: ComboboxOption[];
  label: string;
  placeholder?: string;
  emptyMessage?: string;
  disabled?: boolean;
  className?: string;
};

export function Combobox({
  value,
  onValueChange,
  items,
  label,
  placeholder = "Search…",
  emptyMessage = "No matches",
  disabled,
  className,
}: ComboboxProps) {
  const id = useId();
  const listId = `${id}-list`;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const wrapper = useRef<HTMLDivElement>(null);

  const selected = items.find((item) => item.value === value);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return items;
    return items.filter((item) => item.label.toLowerCase().includes(needle));
  }, [items, query]);

  function close() {
    setOpen(false);
    setQuery("");
    setActiveIndex(0);
  }

  function choose(option: ComboboxOption) {
    onValueChange(option.value);
    close();
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        return;
      }
      setActiveIndex((index) => Math.min(index + 1, filtered.length - 1));
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((index) => Math.max(index - 1, 0));
      return;
    }
    if (event.key === "Enter") {
      if (!open) return;
      event.preventDefault();
      const option = filtered[activeIndex];
      if (option) choose(option);
      return;
    }
    if (event.key === "Escape") {
      if (!open) return;
      event.preventDefault();
      close();
      return;
    }
    if (event.key === "Tab") {
      if (open) close();
    }
  }

  const optionId = (index: number) => `${id}-option-${index}`;

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      <label
        htmlFor={id}
        className="text-label-sm font-semibold uppercase tracking-[0.6px] text-muted"
      >
        {label}
      </label>

      <div
        ref={wrapper}
        className="relative"
        onBlur={(event) => {
          if (!wrapper.current?.contains(event.relatedTarget as Node | null)) close();
        }}
      >
        <input
          id={id}
          type="text"
          role="combobox"
          autoComplete="off"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          aria-autocomplete="list"
          aria-activedescendant={open ? optionId(activeIndex) : undefined}
          disabled={disabled}
          data-testid="combobox-input"
          value={open ? query : (selected?.label ?? "")}
          placeholder={placeholder}
          onChange={(event) => {
            setQuery(event.target.value);
            setOpen(true);
            setActiveIndex(0);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={handleKeyDown}
          className={cn(
            "h-9 w-full rounded-control border border-hairline bg-surface-2 px-3 text-body-md text-ink",
            "placeholder:text-muted focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:outline-none",
            "disabled:pointer-events-none disabled:opacity-50",
          )}
        />

        {open ? (
          <ul
            id={listId}
            role="listbox"
            aria-label={label}
            data-testid="combobox-list"
            className="absolute z-40 mt-1 max-h-56 w-full overflow-auto rounded-card border border-hairline bg-surface-2 p-1 shadow-soft"
          >
            {filtered.length === 0 ? (
              <li className="px-2 py-1.5 text-body-sm text-muted">{emptyMessage}</li>
            ) : (
              filtered.map((option, index) => (
                <li
                  key={option.value}
                  id={optionId(index)}
                  role="option"
                  aria-selected={option.value === value}
                  data-active={index === activeIndex ? "true" : undefined}
                  onMouseDown={(event) => {
                    // Keep focus on the input so the blur handler does not fire
                    // before the click lands.
                    event.preventDefault();
                    choose(option);
                  }}
                  className={cn(
                    "flex cursor-default items-center justify-between gap-2 rounded-sm px-2 py-1.5",
                    "text-body-md text-ink data-[active=true]:bg-surface-3",
                  )}
                >
                  <span className="truncate">{option.label}</span>
                  {option.hint ? (
                    <span className="shrink-0 text-body-sm text-muted">{option.hint}</span>
                  ) : null}
                </li>
              ))
            )}
          </ul>
        ) : null}
      </div>
    </div>
  );
}
