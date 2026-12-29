export type TabId = "overview" | "holdings" | "trades" | "sync";

export interface HoldingsFilters {
  account: string;
  assetClass: string;
  q: string;
  includeExcluded: boolean;
}

export interface TradesFilters {
  account: string;
  side: "" | "BUY" | "SELL";
  month: string;
  q: string;
}

export interface RouteState {
  tab: TabId;
  holdings: HoldingsFilters;
  trades: TradesFilters;
}

export function parseLocation(loc: Location = window.location): RouteState {
  const path = loc.pathname.replace(/\/+$/, "") || "/";
  let tab: TabId = "overview";
  if (path === "/holdings") tab = "holdings";
  else if (path === "/trades") tab = "trades";
  else if (path === "/sync") tab = "sync";

  const params = new URLSearchParams(loc.search);
  const rawSide = params.get("side");
  const side: TradesFilters["side"] = rawSide === "BUY" || rawSide === "SELL" ? rawSide : "";

  return {
    tab,
    holdings: {
      account: params.get("account") || "",
      assetClass: params.get("assetClass") || "",
      q: params.get("q") || "",
      includeExcluded: params.get("excluded") === "1",
    },
    trades: {
      account: params.get("account") || "",
      side,
      month: params.get("month") || "",
      q: params.get("q") || "",
    },
  };
}

export function buildPath(
  tab: TabId,
  opts?: { holdings?: Partial<HoldingsFilters>; trades?: Partial<TradesFilters> }
): string {
  if (tab === "overview") return "/";
  if (tab === "sync") return "/sync";

  const params = new URLSearchParams();
  if (tab === "holdings") {
    const h = opts?.holdings;
    if (h?.account) params.set("account", h.account);
    if (h?.assetClass) params.set("assetClass", h.assetClass);
    if (h?.q) params.set("q", h.q);
    if (h?.includeExcluded) params.set("excluded", "1");
    const qs = params.toString();
    return qs ? `/holdings?${qs}` : "/holdings";
  }

  const t = opts?.trades;
  if (t?.account) params.set("account", t.account);
  if (t?.side) params.set("side", t.side);
  if (t?.month) params.set("month", t.month);
  if (t?.q) params.set("q", t.q);
  const qs = params.toString();
  return qs ? `/trades?${qs}` : "/trades";
}

export function navigateTo(url: string, replace = false): void {
  if (window.location.pathname + window.location.search === url) return;
  if (replace) {
    window.history.replaceState(null, "", url);
  } else {
    window.history.pushState(null, "", url);
  }
}
