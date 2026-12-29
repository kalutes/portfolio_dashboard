import type {
  AllocationGroupBy,
  AllocationResponse,
  AssetTag,
  Currency,
  HistoricalSnapshot,
  HistoryResponse,
  HoldingsResponse,
  ManualAccount,
  ManualHolding,
  ManualSnapshot,
  MonthlyTradesResponse,
  PortfolioOverview,
  SyncHealth,
  TradeAccountLink,
  TradesResponse,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export interface AuthStatus {
  auth_enabled: boolean;
  authenticated: boolean;
}

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, { credentials: "same-origin", ...init });
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      // ignore non-json body
    }
    throw new ApiError(resp.status, detail);
  }
  return resp.json() as Promise<T>;
}

export function fetchAuthStatus(): Promise<AuthStatus> {
  return apiFetch<AuthStatus>("/api/auth/status");
}

export function loginWithPassword(password: string): Promise<AuthStatus> {
  return apiFetch<AuthStatus>("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
}

export function logoutSession(): Promise<AuthStatus> {
  return apiFetch<AuthStatus>("/api/auth/logout", { method: "POST" });
}

export function fetchOverview(currency: Currency): Promise<PortfolioOverview> {
  return apiFetch<PortfolioOverview>(`/api/portfolio/overview?currency=${currency}`);
}

export function fetchAllocation(groupBy: AllocationGroupBy, currency: Currency): Promise<AllocationResponse> {
  return apiFetch<AllocationResponse>(`/api/portfolio/allocation?group_by=${groupBy}&currency=${currency}`);
}

export function fetchHoldings(params: {
  currency: Currency;
  account?: string;
  assetClass?: string;
  symbol?: string;
  includeExcluded?: boolean;
}): Promise<HoldingsResponse> {
  const q = new URLSearchParams({ currency: params.currency, include_lots: "true" });
  if (params.account) q.set("account", params.account);
  if (params.assetClass) q.set("asset_class", params.assetClass);
  if (params.symbol) q.set("symbol", params.symbol);
  if (params.includeExcluded) q.set("include_excluded", "true");
  return apiFetch<HoldingsResponse>(`/api/portfolio/holdings?${q.toString()}`);
}

export function fetchHistory(currency: Currency, granularity: "daily" | "weekly" | "monthly" = "daily"): Promise<HistoryResponse> {
  return apiFetch<HistoryResponse>(`/api/portfolio/history?currency=${currency}&granularity=${granularity}`);
}

export function fetchHistoricalSnapshot(day: string, currency: Currency, signal?: AbortSignal): Promise<HistoricalSnapshot> {
  return apiFetch<HistoricalSnapshot>(`/api/portfolio/history/${day}?currency=${currency}`, { signal });
}

export function fetchTrades(params: {
  currency: Currency;
  account?: string;
  side?: string;
  startDate?: string;
  endDate?: string;
  query?: string;
  limit?: number;
  offset?: number;
}): Promise<TradesResponse> {
  const q = new URLSearchParams({ currency: params.currency });
  if (params.account) q.set("account", params.account);
  if (params.side) q.set("side", params.side);
  if (params.startDate) q.set("start_date", params.startDate);
  if (params.endDate) q.set("end_date", params.endDate);
  if (params.query) q.set("query", params.query);
  if (params.limit !== undefined) q.set("limit", String(params.limit));
  if (params.offset !== undefined) q.set("offset", String(params.offset));
  return apiFetch<TradesResponse>(`/api/trades?${q.toString()}`);
}

export function fetchMonthlyTrades(currency: Currency, months = 12): Promise<MonthlyTradesResponse> {
  return apiFetch<MonthlyTradesResponse>(`/api/trades/monthly?currency=${currency}&months=${months}`);
}

export function fetchManualSnapshot(): Promise<ManualSnapshot> {
  return apiFetch<ManualSnapshot>("/api/manual");
}

export function createManualAccount(name: string, institution: string): Promise<ManualAccount> {
  return apiFetch<ManualAccount>("/api/manual/accounts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, institution }),
  });
}

export function updateManualAccount(id: string, name: string, institution: string): Promise<ManualAccount> {
  return apiFetch<ManualAccount>(`/api/manual/accounts/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, institution }),
  });
}

export function deleteManualAccount(id: string): Promise<{ deleted: boolean }> {
  return apiFetch<{ deleted: boolean }>(`/api/manual/accounts/${id}`, { method: "DELETE" });
}

export interface ManualHoldingPayload {
  account_id: string;
  symbol: string;
  description: string;
  quantity: number;
  cash_equivalent: boolean;
  quote_symbol: string;
  manual_value: number | null;
  manual_as_of: string | null;
  cost_basis: number | null;
  acquired_date: string | null;
}

export function createManualHolding(payload: ManualHoldingPayload): Promise<ManualHolding> {
  return apiFetch<ManualHolding>("/api/manual/holdings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateManualHolding(id: string, payload: ManualHoldingPayload): Promise<ManualHolding> {
  return apiFetch<ManualHolding>(`/api/manual/holdings/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deleteManualHolding(id: string): Promise<{ deleted: boolean }> {
  return apiFetch<{ deleted: boolean }>(`/api/manual/holdings/${id}`, { method: "DELETE" });
}

export function fetchAssetTags(): Promise<AssetTag[]> {
  return apiFetch<AssetTag[]>("/api/tags");
}

export function upsertAssetTag(tag: {
  symbol: string;
  asset_class: string;
  region?: string | null;
  theme?: string | null;
  notes?: string | null;
}): Promise<AssetTag> {
  return apiFetch<AssetTag>("/api/tags", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(tag),
  });
}

export function deleteAssetTag(symbol: string): Promise<{ deleted: boolean }> {
  return apiFetch<{ deleted: boolean }>(`/api/tags/${encodeURIComponent(symbol)}`, { method: "DELETE" });
}

export function fetchSyncHealth(): Promise<SyncHealth> {
  return apiFetch<SyncHealth>("/api/sync/status");
}

export function triggerSnapshotSync(): Promise<{ summary?: string; status: string }> {
  return apiFetch("/api/sync/snapshot", { method: "POST" });
}

export function triggerTradeSync(): Promise<{ summary?: string; status: string }> {
  return apiFetch("/api/sync/trades", { method: "POST" });
}

export function triggerFxSync(): Promise<{ summary?: string; status: string }> {
  return apiFetch("/api/sync/fx", { method: "POST" });
}

export function triggerQuotesSync(): Promise<{ status: string; accounts: number }> {
  return apiFetch("/api/sync/quotes", { method: "POST" });
}

export function triggerAllSync(): Promise<Record<string, { status?: string; summary?: string; error?: string }>> {
  return apiFetch("/api/sync/all", { method: "POST" });
}

export function upsertExclusion(accountId: string, reason: string): Promise<{ accountId: string; reason: string }> {
  return apiFetch("/api/exclusions", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ account_id: accountId, reason }),
  });
}

export function deleteExclusion(accountId: string): Promise<{ deleted: boolean }> {
  return apiFetch(`/api/exclusions/${encodeURIComponent(accountId)}`, { method: "DELETE" });
}

export function upsertTradeLink(link: {
  account_id: string;
  account: string;
  institution: string;
  covered_through: string;
}): Promise<TradeAccountLink> {
  return apiFetch("/api/trades/links", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(link),
  });
}

export function deleteTradeLink(accountId: string): Promise<{ deleted: boolean }> {
  return apiFetch(`/api/trades/links/${encodeURIComponent(accountId)}`, { method: "DELETE" });
}

export function replayTrades(): Promise<{ added: number; matched: number; review: number; unchanged: number }> {
  return apiFetch("/api/trades/replay", { method: "POST" });
}
