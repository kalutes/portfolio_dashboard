export type Currency = "USD" | "JPY";
export type AllocationGroupBy = "symbol" | "asset_class" | "account" | "institution" | "kind";

export interface AccountSummary {
  id: string;
  raw_manual_id: string | null;
  name: string;
  institution: string;
  suffix: string | null;
  type: string;
  manual: boolean;
  excluded: boolean;
  exclusion_reason: string | null;
  total: number | null;
  total_usd: number | null;
  cash: number | null;
  position_count: number;
  as_of: string | null;
  stale: boolean;
  syncing: boolean;
  holdings_unavailable: boolean;
  notes: string[];
  error: string | null;
}

export interface ConnectionSummary {
  id: string;
  name: string;
  status: string;
}

export interface PortfolioOverview {
  as_of_date: string;
  last_synced_at: string | null;
  display_currency: Currency;
  latest_usd_jpy_rate: number | null;
  fx_rate_date: string | null;
  total_value: number | null;
  total_value_usd: number | null;
  invested_value: number | null;
  brokerage_cash: number | null;
  total_cost_basis: number | null;
  total_unrealized_gain: number | null;
  total_unrealized_gain_pct: number | null;
  basis_estimated: boolean;
  included_account_count: number;
  excluded_account_count: number;
  position_count: number;
  missing_totals_count: number;
  missing_cash: boolean;
  has_partial_errors: boolean;
  accounts: AccountSummary[];
  connections: ConnectionSummary[];
  tagging: {
    total_symbols: number;
    tagged_symbols: number;
    untagged_symbols: number;
    tagged_pct: number;
  };
  trade_sync: {
    attempted_at: string | null;
    pending_review: number;
    failed_accounts: number;
    total_trades: number;
  };
  history_coverage: {
    days: number;
    earliest_date: string | null;
    latest_date: string | null;
    historical_through: string | null;
  };
  cashflow_url: string | null;
}

export interface AllocationSegment {
  kind: "basis" | "gain" | "value" | "cash";
  amount: number;
  amount_usd: number;
}

export interface AllocationRow {
  symbol: string;
  key: string;
  amount: number | null;
  amount_usd: number;
  percent: number | null;
  cost_basis: number | null;
  gain: number | null;
  gain_percent: number | null;
  is_cash: boolean;
  basis_estimated: boolean;
  missing_basis_value: number | null;
  position_count: number;
  asset_class: string | null;
  region: string | null;
  theme: string | null;
  institution: string | null;
  segments: AllocationSegment[];
}

export interface AllocationResponse {
  group_by: AllocationGroupBy;
  display_currency: Currency;
  latest_usd_jpy_rate: number | null;
  partial: boolean;
  chartable: boolean;
  total: number | null;
  total_usd: number;
  concentration: {
    top_1_pct: number | null;
    top_3_pct: number | null;
    top_5_pct: number | null;
    hhi: number | null;
  };
  rows: AllocationRow[];
}

export interface TaxLot {
  date: string | null;
  quantity: number | null;
  cost_basis: number | null;
}

export interface HoldingItem {
  id: string | null;
  account_id: string;
  raw_manual_id: string | null;
  account_name: string;
  institution: string;
  manual: boolean;
  excluded: boolean;
  symbol: string;
  description: string;
  kind: string;
  cash_equivalent: boolean;
  units: number | null;
  price: number | null;
  price_usd: number | null;
  value: number | null;
  value_usd: number | null;
  cost_basis: number | null;
  gain: number | null;
  gain_percent: number | null;
  basis_estimated: boolean;
  missing_basis_value: number | null;
  acquired_date: string | null;
  as_of: string | null;
  asset_class: string | null;
  region: string | null;
  theme: string | null;
  quote_symbol: string | null;
  manual_value: number | null;
  manual_as_of: string | null;
  lot_count: number;
  lots?: TaxLot[];
}

export interface HoldingsResponse {
  display_currency: Currency;
  latest_usd_jpy_rate: number | null;
  count: number;
  total_value: number | null;
  total_cost_basis: number | null;
  holdings: HoldingItem[];
}

export interface HistoryPoint {
  day: string;
  total: number | null;
  known: number;
  missing: number;
  estimated: number;
  stale: boolean;
}

export interface HistoryResponse {
  display_currency: Currency;
  granularity: "daily" | "weekly" | "monthly";
  latest_usd_jpy_rate: number | null;
  summary: {
    point_count: number;
    start_date: string | null;
    end_date: string | null;
    start_value: number | null;
    end_value: number | null;
    change: number | null;
    change_pct: number | null;
    peak_value: number | null;
    peak_date: string | null;
    max_drawdown_pct: number | null;
    unpriced_days: number;
    stale_days: number;
  };
  points: HistoryPoint[];
}

export interface HistoricalHolding {
  symbol: string;
  quantity: number | null;
  value: number | null;
  method: string;
  previous: string | null;
  next: string | null;
}

export interface HistoricalSnapshot {
  day: string;
  display_currency: Currency;
  fx_rate_used: number | null;
  total: number | null;
  known: number | null;
  missing: number;
  estimated: number;
  stale: boolean;
  retrieved_at: string | null;
  holdings: HistoricalHolding[];
}

export interface TradeRecord {
  id: string;
  date: string;
  symbol: string;
  description: string;
  account: string;
  institution: string;
  side: "BUY" | "SELL";
  quantity: number;
  price: number | null;
  price_usd: number | null;
  amount: number | null;
  amount_usd: number | null;
  date_basis: string;
  source: string;
  notes: string;
}

export interface TradesResponse {
  display_currency: Currency;
  latest_usd_jpy_rate: number | null;
  total_count: number;
  has_more: boolean;
  accounts: string[];
  summary: {
    buy_count: number;
    sell_count: number;
    total_bought: number;
    total_sold: number;
    net_deployed: number;
  };
  trades: TradeRecord[];
}

export interface MonthlyTradeBucket {
  month: string;
  bought: number;
  sold: number;
  net_deployed: number;
  buy_count: number;
  sell_count: number;
  top_symbols: Array<{ symbol: string; net_amount: number }>;
}

export interface MonthlyTradesResponse {
  display_currency: Currency;
  latest_usd_jpy_rate: number | null;
  months: MonthlyTradeBucket[];
}

export interface ManualAccount {
  id: string;
  name: string;
  institution: string;
}

export interface ManualHolding {
  id: string;
  accountId: string;
  symbol: string;
  description: string;
  quantity: number;
  cashEquivalent: boolean;
  quoteSymbol: string;
  manualValue: number | null;
  manualAsOf: string | null;
  costBasis: number | null;
  acquiredDate: string | null;
  quotePrice: number | null;
  quoteAsOf: string | null;
  quoteRetrievedAt: string | null;
}

export interface ManualSnapshot {
  accounts: ManualAccount[];
  holdings: ManualHolding[];
}

export interface AssetTag {
  symbol: string;
  asset_class: string;
  region: string | null;
  theme: string | null;
  notes: string | null;
  updated_at: string;
}

export interface SyncRun {
  id: string;
  job: string;
  trigger: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  summary: string | null;
  error: string | null;
}

export interface TradeAccountLink {
  accountId: string;
  account: string;
  institution: string;
  coveredThrough: string;
}

export interface ReviewRecord {
  accountId: string;
  activityId: string;
  activity: {
    id: string;
    type: string;
    date: string | null;
    symbol: string;
    quantity: number | null;
    price: number | null;
    amount: number | null;
    side: string | null;
  };
  status: string;
  tradeId: string | null;
  reason: string;
  observedAt: string;
}

export interface SyncHealth {
  snaptrade_configured: boolean;
  last_portfolio_sync: string | null;
  connections: ConnectionSummary[];
  brokerage_accounts: Array<{
    id: string;
    name: string;
    institution: string;
    suffix: string | null;
    excluded: boolean;
  }>;
  latest_snapshot: {
    date: string | null;
    stale: boolean;
    unpriced_holdings: number;
    retrieved_at: string | null;
  };
  cached_sources_count: number;
  stale_sources_count: number;
  fx_latest_date: string | null;
  fx_latest_rate: number | null;
  exclusions: Array<{ accountId: string; reason: string }>;
  trade_account_links: TradeAccountLink[];
  trade_sync_state: Array<{
    accountId: string;
    attemptedAt: string;
    succeededAt: string | null;
    failed: boolean;
  }>;
  pending_review_count: number;
  review_queue: ReviewRecord[];
  recent_runs: SyncRun[];
}
