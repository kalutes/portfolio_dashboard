import { useEffect, useState } from "react";
import { Search, X } from "lucide-react";
import { fetchMonthlyTrades, fetchTrades } from "../api";
import { formatMoney, formatUnits, monthLabel } from "../format";
import type { TradesFilters } from "../router";
import type { Currency, MonthlyTradeBucket, TradeRecord, TradesResponse } from "../types";

interface TradesViewProps {
  currency: Currency;
  filters: TradesFilters;
  onChangeFilters: (next: TradesFilters) => void;
  refreshKey: number;
}

const PAGE_SIZE = 50;

function monthBounds(yyyyMm: string): { start: string; end: string } {
  const [yStr, mStr] = yyyyMm.split("-");
  const y = Number(yStr);
  const m = Number(mStr);
  const lastDay = new Date(y, m, 0).getDate();
  return {
    start: `${yStr}-${mStr}-01`,
    end: `${yStr}-${mStr}-${String(lastDay).padStart(2, "0")}`,
  };
}

export function TradesView({ currency, filters, onChangeFilters, refreshKey }: TradesViewProps) {
  const [searchInput, setSearchInput] = useState(filters.q);
  const [rows, setRows] = useState<TradeRecord[]>([]);
  const [meta, setMeta] = useState<Omit<TradesResponse, "trades"> | null>(null);
  const [monthly, setMonthly] = useState<MonthlyTradeBucket[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setSearchInput(filters.q);
  }, [filters.q]);

  useEffect(() => {
    const trimmed = searchInput.trim();
    if (trimmed === filters.q) return;
    const id = window.setTimeout(() => {
      onChangeFilters({ ...filters, q: trimmed });
    }, 250);
    return () => window.clearTimeout(id);
  }, [searchInput, filters, onChangeFilters]);

  useEffect(() => {
    let cancelled = false;
    fetchMonthlyTrades(currency, 12)
      .then((res) => {
        if (!cancelled) setMonthly(res.months);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [currency, refreshKey]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    const bounds = filters.month ? monthBounds(filters.month) : null;
    fetchTrades({
      currency,
      account: filters.account || undefined,
      side: filters.side || undefined,
      startDate: bounds?.start,
      endDate: bounds?.end,
      query: filters.q || undefined,
      limit: PAGE_SIZE,
      offset: 0,
    })
      .then((res) => {
        if (cancelled) return;
        setRows(res.trades);
        const { trades: _omit, ...rest } = res;
        void _omit;
        setMeta(rest);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [currency, filters.account, filters.side, filters.month, filters.q, refreshKey]);

  async function loadMore() {
    setLoadingMore(true);
    try {
      const bounds = filters.month ? monthBounds(filters.month) : null;
      const res = await fetchTrades({
        currency,
        account: filters.account || undefined,
        side: filters.side || undefined,
        startDate: bounds?.start,
        endDate: bounds?.end,
        query: filters.q || undefined,
        limit: PAGE_SIZE,
        offset: rows.length,
      });
      setRows((prev) => [...prev, ...res.trades]);
      const { trades: _omit, ...rest } = res;
      void _omit;
      setMeta(rest);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <div className="space-y-3">
      {/* Compact Monthly Activity Strip */}
      {monthly.length > 0 && (
        <div className="p-3.5 rounded-xl bg-[#121621] border border-[#1E2534] space-y-2">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Recent Monthly Activity
          </div>
          <div className="flex gap-2 overflow-x-auto pb-1">
            {monthly.slice(0, 8).map((m) => {
              const active = filters.month === m.month;
              return (
                <button
                  key={m.month}
                  type="button"
                  onClick={() => onChangeFilters({ ...filters, month: active ? "" : m.month })}
                  className={`shrink-0 px-3 py-2 rounded-lg border text-left transition ${
                    active
                      ? "bg-[#182030] border-emerald-500/50"
                      : "bg-[#0C0F17] border-[#1C2333] hover:border-[#2A3548]"
                  }`}
                >
                  <div className="text-[11px] font-mono text-slate-400">{monthLabel(m.month)}</div>
                  <div
                    className={`text-xs font-semibold font-mono tabular-nums mt-0.5 ${
                      m.net_deployed >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    {formatMoney(m.net_deployed, currency, true)}
                  </div>
                  <div className="text-[10px] font-mono text-slate-500">
                    {m.buy_count}B / {m.sell_count}S
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Filter Bar (stacks vertically on mobile) */}
      <div className="p-3 rounded-xl bg-[#121621] border border-[#1E2534] space-y-2.5">
        <div className="grid grid-cols-1 sm:flex sm:flex-wrap sm:items-center gap-2">
          <div className="relative sm:flex-1 sm:min-w-[180px]">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search symbol, account, date..."
              className="w-full pl-8 pr-3 py-2 sm:py-1.5 rounded-lg text-xs bg-[#0C0F17] border border-[#263042] text-slate-100 placeholder:text-slate-500 outline-none focus:border-emerald-500/70"
            />
          </div>

          <select
            value={filters.account}
            onChange={(e) => onChangeFilters({ ...filters, account: e.target.value })}
            className="w-full sm:w-auto sm:max-w-[240px] min-w-0 px-2.5 py-2 sm:py-1.5 rounded-lg text-xs bg-[#0C0F17] border border-[#263042] text-slate-200 outline-none focus:border-emerald-500/70"
          >
            <option value="">All Accounts</option>
            {(meta?.accounts ?? []).map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>

          <div className="grid grid-cols-3 sm:inline-flex rounded-lg p-0.5 bg-[#0C0F17] border border-[#263042] text-xs">
            {(
              [
                ["", "All"],
                ["BUY", "Buys"],
                ["SELL", "Sells"],
              ] as const
            ).map(([val, label]) => (
              <button
                key={label}
                type="button"
                onClick={() => onChangeFilters({ ...filters, side: val })}
                className={`px-2.5 py-1.5 sm:py-1 rounded-md font-medium text-center transition ${
                  filters.side === val ? "bg-[#1E293B] text-slate-50" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-3 font-mono tabular-nums">
            {meta && (
              <>
                <span className="text-emerald-400">
                  Buy {formatMoney(meta.summary.total_bought, currency)} ({meta.summary.buy_count})
                </span>
                <span className="text-rose-400">
                  Sell {formatMoney(meta.summary.total_sold, currency)} ({meta.summary.sell_count})
                </span>
              </>
            )}
            {filters.month && (
              <button
                type="button"
                onClick={() => onChangeFilters({ ...filters, month: "" })}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
              >
                {monthLabel(filters.month)}
                <X className="w-3 h-3" />
              </button>
            )}
          </div>
          <span className="font-mono text-slate-500">
            {loading ? "..." : `${rows.length} / ${meta?.total_count ?? rows.length}`}
          </span>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">{error}</div>
      )}

      {/* Trades Ledger */}
      <div className="rounded-xl overflow-hidden bg-[#121621] border border-[#1E2534]">
        {loading ? (
          <div className="p-8 text-center text-xs text-slate-500">Loading trades...</div>
        ) : rows.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500">No recorded trades match these filters.</div>
        ) : (
          <div className="divide-y divide-[#1C2333]">
            {rows.map((t) => (
              <div key={t.id} className="flex items-start justify-between gap-2.5 px-3.5 sm:px-4 py-2.5 hover:bg-white/[0.02] transition">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className={`text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded border shrink-0 ${
                        t.side === "BUY"
                          ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                          : "bg-rose-500/15 text-rose-300 border-rose-500/30"
                      }`}
                    >
                      {t.side}
                    </span>
                    <span className="text-xs font-semibold font-mono text-slate-100 shrink-0">{t.symbol}</span>
                    {t.description !== t.symbol && (
                      <span className="text-xs text-slate-400 truncate">{t.description}</span>
                    )}
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5 truncate">
                    <span className="font-mono text-slate-400">{t.date}</span>
                    {" · "}
                    <span>
                      {t.institution} · {t.account}
                    </span>
                  </div>
                </div>

                <div className="text-right font-mono tabular-nums shrink-0">
                  <div className="text-xs font-semibold text-slate-100">{formatMoney(t.amount, currency)}</div>
                  <div className="text-[11px] text-slate-500">
                    {formatUnits(t.quantity)} {t.price !== null ? `@ ${formatMoney(t.price, currency)}` : "units"}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {meta?.has_more && (
        <div className="flex justify-center pt-1">
          <button
            type="button"
            onClick={() => void loadMore()}
            disabled={loadingMore}
            className="px-4 py-2 rounded-lg text-xs font-medium bg-[#121621] border border-[#263042] text-slate-200 hover:bg-[#182030] disabled:opacity-50"
          >
            {loadingMore ? "Loading..." : "Load more"}
          </button>
        </div>
      )}
    </div>
  );
}
