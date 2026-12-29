import { ArrowRight } from "lucide-react";
import { formatMoney, formatPercent, formatShortDateTime } from "../format";
import type {
  AllocationGroupBy,
  AllocationResponse,
  Currency,
  HistoryResponse,
  PortfolioOverview,
} from "../types";
import { AllocationDonut } from "./AllocationDonut";
import { HistoryChart } from "./HistoryChart";

interface OverviewViewProps {
  currency: Currency;
  overview: PortfolioOverview | null;
  allocation: AllocationResponse | null;
  allocGroupBy: AllocationGroupBy;
  onChangeAllocGroupBy: (g: AllocationGroupBy) => void;
  history: HistoryResponse | null;
  onSelectAccount: (accountName: string) => void;
  onSelectSymbol: (symbol: string) => void;
  onGoHoldings: () => void;
}

export function OverviewView({
  currency,
  overview,
  allocation,
  allocGroupBy,
  onChangeAllocGroupBy,
  history,
  onSelectAccount,
  onSelectSymbol,
  onGoHoldings,
}: OverviewViewProps) {
  const gain = overview?.total_unrealized_gain ?? null;
  const gainPct = overview?.total_unrealized_gain_pct ?? null;
  const cashPct =
    overview && overview.total_value && overview.brokerage_cash !== null && overview.total_value > 0
      ? (overview.brokerage_cash / overview.total_value) * 100
      : null;

  return (
    <div className="space-y-4">
      {/* Partial Warning Banner */}
      {overview?.has_partial_errors && (
        <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-300">
          Some brokerage sections are incomplete or carried forward from an earlier sync. Available balances remain visible.
        </div>
      )}

      {/* KPI Row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="p-4 rounded-xl bg-[#121621] border border-[#1E2534]">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Portfolio Value</span>
            {overview && overview.excluded_account_count > 0 && (
              <span className="font-mono text-[11px] text-slate-500">
                {overview.excluded_account_count} excl
              </span>
            )}
          </div>
          <div className="text-2xl font-semibold font-mono tabular-nums text-slate-50 mt-1">
            {formatMoney(overview?.total_value, currency)}
          </div>
          <div className="text-[11px] font-mono text-slate-500 mt-1">
            Sync: {formatShortDateTime(overview?.last_synced_at)}
          </div>
        </div>

        <div className="p-4 rounded-xl bg-[#121621] border border-[#1E2534]">
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Unrealized G/L</span>
            {overview?.basis_estimated && (
              <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                est
              </span>
            )}
          </div>
          <div
            className={`text-2xl font-semibold font-mono tabular-nums mt-1 ${
              gain === null ? "text-slate-400" : gain >= 0 ? "text-emerald-400" : "text-rose-400"
            }`}
          >
            {formatMoney(gain, currency, true)}
          </div>
          <div className="text-xs font-mono tabular-nums text-slate-500 mt-1">
            {gainPct !== null ? formatPercent(gainPct) : "Basis unavailable"}
          </div>
        </div>

        <div className="p-4 rounded-xl bg-[#121621] border border-[#1E2534]">
          <div className="text-xs text-slate-400">Brokerage Cash</div>
          <div className="text-2xl font-semibold font-mono tabular-nums text-slate-50 mt-1">
            {formatMoney(overview?.brokerage_cash, currency)}
          </div>
          <div className="text-xs font-mono tabular-nums text-slate-500 mt-1">
            {cashPct !== null ? `${cashPct.toFixed(1)}% of portfolio` : "—"}
          </div>
        </div>

        <button
          type="button"
          onClick={onGoHoldings}
          className="text-left p-4 rounded-xl bg-[#121621] border border-[#1E2534] hover:border-[#2A3548] transition"
        >
          <div className="flex items-center justify-between text-xs text-slate-400">
            <span>Accounts</span>
            <ArrowRight className="w-3.5 h-3.5 text-slate-500" />
          </div>
          <div className="text-2xl font-semibold font-mono tabular-nums text-slate-50 mt-1">
            {overview?.included_account_count ?? 0}
          </div>
          <div className="text-xs font-mono tabular-nums text-slate-500 mt-1">
            {overview?.position_count ?? 0} positions
          </div>
        </button>
      </div>

      {/* Allocation Card */}
      <div className="p-4 rounded-xl bg-[#121621] border border-[#1E2534] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Allocation</h2>
            {allocation?.partial && (
              <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                Partial
              </span>
            )}
          </div>
          <div className="inline-flex rounded-lg p-0.5 bg-[#0C0F17] border border-[#263042] text-xs">
            {(
              [
                ["symbol", "Symbol"],
                ["asset_class", "Asset Class"],
                ["account", "Account"],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => onChangeAllocGroupBy(val)}
                className={`px-2.5 py-1 rounded-md font-medium transition ${
                  allocGroupBy === val ? "bg-[#1E293B] text-slate-50" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {allocation ? (
          <AllocationDonut allocation={allocation} currency={currency} onSelectSymbol={onSelectSymbol} />
        ) : (
          <div className="py-8 text-center text-xs text-slate-500">Loading allocation...</div>
        )}
      </div>

      {/* Historical Portfolio Chart */}
      <HistoryChart history={history} currency={currency} />

      {/* Accounts Grid (matches Cashflow Balances card) */}
      <div className="p-4 rounded-xl bg-[#121621] border border-[#1E2534]">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Accounts</h2>
          <button
            type="button"
            onClick={onGoHoldings}
            className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-emerald-400 transition"
          >
            Holdings <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {!overview || overview.accounts.length === 0 ? (
          <div className="text-xs text-slate-500 py-4 text-center">No accounts synced yet</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {overview.accounts.map((a) => (
              <button
                key={a.id}
                type="button"
                onClick={() => onSelectAccount(a.name)}
                className={`text-left flex items-center justify-between gap-3 p-3 rounded-lg bg-[#0C0F17] border transition ${
                  a.excluded
                    ? "border-[#1C2333] opacity-60 hover:opacity-80"
                    : "border-[#1C2333] hover:border-[#2A3548]"
                }`}
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span
                      className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                        a.excluded
                          ? "bg-slate-500"
                          : a.error || a.holdings_unavailable
                            ? "bg-rose-400"
                            : a.stale || a.syncing
                              ? "bg-amber-400"
                              : "bg-emerald-400"
                      }`}
                    />
                    <span className="text-xs font-medium text-slate-100 truncate">{a.name}</span>
                    {a.manual && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-violet-500/10 text-violet-300 border border-violet-500/20 shrink-0">
                        Manual
                      </span>
                    )}
                    {a.excluded && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-700/50 text-slate-400 shrink-0">
                        Excluded
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5 pl-3.5 truncate">
                    {a.institution}
                    {a.suffix ? ` · ••••${a.suffix}` : ""} ·{" "}
                    <span className="font-mono">{formatShortDateTime(a.as_of)}</span>
                  </div>
                </div>

                <div className="text-right font-mono tabular-nums shrink-0">
                  <div className="text-sm font-semibold text-slate-50">{formatMoney(a.total, currency)}</div>
                  <div className="text-xs text-slate-500">
                    {a.position_count} pos · cash {formatMoney(a.cash, currency)}
                  </div>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
