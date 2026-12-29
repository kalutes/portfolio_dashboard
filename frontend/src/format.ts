import type { Currency } from "./types";

export function formatMoney(val: number | null | undefined, currency: Currency, showSign = false): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : showSign && val > 0 ? "+" : "";
  if (currency === "JPY") {
    return `${sign}¥${Math.round(abs).toLocaleString("en-US")}`;
  }
  return `${sign}$${abs.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatMoneyCompact(val: number | null | undefined, currency: Currency): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  const sym = currency === "JPY" ? "¥" : "$";
  if (abs >= 1_000_000_000) return `${sign}${sym}${(abs / 1_000_000_000).toFixed(1)}B`;
  if (abs >= 1_000_000) return `${sign}${sym}${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}${sym}${(abs / 1_000).toFixed(0)}k`;
  return `${sign}${sym}${Math.round(abs)}`;
}

export function formatPercent(val: number | null | undefined, showSign = true): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  const sign = showSign && val > 0 ? "+" : "";
  return `${sign}${val.toFixed(2)}%`;
}

export function formatShare(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  if (val < 0.1) return "<0.1%";
  return `${val.toFixed(1)}%`;
}

export function formatUnits(val: number | null | undefined): string {
  if (val === null || val === undefined || !Number.isFinite(val)) return "—";
  return val.toLocaleString("en-US", { maximumFractionDigits: 6 });
}

export function formatShortDateTime(iso: string | null | undefined): string {
  if (!iso) return "Never";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function formatIsoDateLabel(day: string | null | undefined): string {
  if (!day) return "—";
  const d = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return day;
  return d.toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
}

const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function monthLabel(yyyyMm: string): string {
  const [y, m] = yyyyMm.split("-");
  const idx = Number(m) - 1;
  return idx >= 0 && idx < 12 ? `${MONTH_NAMES[idx]} '${y.slice(2)}` : yyyyMm;
}

export function methodLabel(method: string): string {
  if (method.includes("daily_snapshot")) {
    return method.includes("stale") ? "Snapshot (stale)" : "Daily snapshot";
  }
  if (method.includes("interpolation")) return "Interpolated";
  if (method.includes("estimate")) return "Estimated";
  if (method.includes("unavailable")) return "Unpriced";
  if (method === "cash_at_par") return "Cash";
  if (method.includes("statement")) return "Statement";
  if (method === "previous_market_close") return "Prev close";
  return "Market close";
}
