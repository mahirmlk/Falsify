/** Display formatting. Null metrics render as "unknown" — never as 0. */

export function isNullish(v: number | null | undefined): v is null | undefined {
  return v === null || v === undefined;
}

/** Fraction 0..1 -> "87.5%"; null -> "unknown". */
export function pct(v: number | null | undefined, digits = 1): string {
  if (isNullish(v)) return "unknown";
  return `${(v * 100).toFixed(digits)}%`;
}

/** Fraction -> signed percentage points, e.g. "+3.2pp", "-1.0pp". */
export function pp(v: number | null | undefined, digits = 1): string {
  if (isNullish(v)) return "unknown";
  const points = v * 100;
  const sign = points > 0 ? "+" : points < 0 ? "−" : "";
  return `${sign}${Math.abs(points).toFixed(digits)}pp`;
}

/** USD cost; null -> "unknown" (never 0). */
export function money(v: number | null | undefined): string {
  if (isNullish(v)) return "unknown";
  if (v !== 0 && Math.abs(v) < 0.01) return `$${v.toFixed(4)}`;
  return `$${v.toFixed(2)}`;
}

/** Seconds -> "250 ms" / "1.25 s"; null -> "unknown". */
export function latency(v: number | null | undefined): string {
  if (isNullish(v)) return "unknown";
  if (v < 1) return `${Math.round(v * 1000)} ms`;
  return `${v.toFixed(2)} s`;
}

export function num(v: number | null | undefined): string {
  if (isNullish(v)) return "unknown";
  return String(v);
}

export function wilsonText(
  w: [number, number] | null | undefined,
): string {
  if (!w) return "unknown";
  return `${pct(w[0])} – ${pct(w[1])}`;
}

export function shortId(id: string | null | undefined, len = 8): string {
  if (!id) return "—";
  return id.length > len + 2 ? `${id.slice(0, len)}…` : id;
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}
