import { type FormEvent, useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronRight, Pencil, Plus, Search, Tag, X } from "lucide-react";
import { deleteAssetTag, fetchHoldings, upsertAssetTag } from "../api";
import { formatMoney, formatPercent, formatUnits } from "../format";
import type { HoldingsFilters } from "../router";
import type { AccountSummary, Currency, HoldingItem, HoldingsResponse } from "../types";
import { ManualHoldingModal } from "./ManualHoldingModal";

interface HoldingsViewProps {
  currency: Currency;
  accounts: AccountSummary[];
  filters: HoldingsFilters;
  onChangeFilters: (next: HoldingsFilters) => void;
  onDataChanged: () => void;
  refreshKey: number;
}

const ASSET_CLASS_SUGGESTIONS = [
  "US Equity",
  "International Equity",
  "Fixed Income",
  "Crypto",
  "Real Estate",
  "Commodities",
  "Cash",
];

export function HoldingsView({
  currency,
  accounts,
  filters,
  onChangeFilters,
  onDataChanged,
  refreshKey,
}: HoldingsViewProps) {
  const [searchInput, setSearchInput] = useState(filters.q);
  const [data, setData] = useState<HoldingsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedLots, setExpandedLots] = useState<Record<string, boolean>>({});
  const [manualOpen, setManualOpen] = useState(false);
  const [manualFocusHoldingId, setManualFocusHoldingId] = useState<string | null>(null);

  // Quick Asset Tag modal
  const [tagTarget, setTagTarget] = useState<HoldingItem | null>(null);
  const [tagClass, setTagClass] = useState("");
  const [tagRegion, setTagRegion] = useState("");
  const [tagTheme, setTagTheme] = useState("");
  const [tagBusy, setTagBusy] = useState(false);

  useEffect(() => {
    setSearchInput(filters.q);
  }, [filters.q]);

  useEffect(() => {
    const trimmed = searchInput.trim();
    if (trimmed === filters.q) return;
    const id = window.setTimeout(() => {
      onChangeFilters({ ...filters, q: trimmed });
    }, 200);
    return () => window.clearTimeout(id);
  }, [searchInput, filters, onChangeFilters]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchHoldings({
      currency,
      account: filters.account || undefined,
      assetClass: filters.assetClass || undefined,
      symbol: filters.q || undefined,
      includeExcluded: filters.includeExcluded,
    })
      .then((res) => {
        if (!cancelled) setData(res);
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
  }, [currency, filters.account, filters.assetClass, filters.q, filters.includeExcluded, refreshKey]);

  const assetClassOptions = useMemo(() => {
    const set = new Set<string>(["Unclassified"]);
    for (const h of data?.holdings ?? []) {
      if (h.asset_class) set.add(h.asset_class);
    }
    return Array.from(set).sort();
  }, [data]);

  function openTagEditor(h: HoldingItem) {
    setTagTarget(h);
    setTagClass(h.asset_class ?? "");
    setTagRegion(h.region ?? "");
    setTagTheme(h.theme ?? "");
  }

  async function handleSaveTag(e: FormEvent) {
    e.preventDefault();
    if (!tagTarget || !tagClass.trim()) return;
    setTagBusy(true);
    try {
      await upsertAssetTag({
        symbol: tagTarget.symbol,
        asset_class: tagClass.trim(),
        region: tagRegion.trim() || null,
        theme: tagTheme.trim() || null,
      });
      setTagTarget(null);
      onDataChanged();
    } finally {
      setTagBusy(false);
    }
  }

  async function handleDeleteTag(sym: string) {
    setTagBusy(true);
    try {
      await deleteAssetTag(sym);
      setTagTarget(null);
      onDataChanged();
    } finally {
      setTagBusy(false);
    }
  }

  const holdings = data?.holdings ?? [];

  return (
    <div className="space-y-3">
      {/* Filter Bar (stacks vertically on mobile to avoid overflow) */}
      <div className="p-3 rounded-xl bg-[#121621] border border-[#1E2534] space-y-2.5">
        <div className="grid grid-cols-1 sm:flex sm:flex-wrap sm:items-center gap-2">
          <div className="relative sm:flex-1 sm:min-w-[160px]">
            <Search className="w-3.5 h-3.5 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Filter symbol..."
              className="w-full pl-8 pr-3 py-2 sm:py-1.5 rounded-lg text-xs bg-[#0C0F17] border border-[#263042] text-slate-100 placeholder:text-slate-500 outline-none focus:border-emerald-500/70"
            />
          </div>

          <select
            value={filters.account}
            onChange={(e) => onChangeFilters({ ...filters, account: e.target.value })}
            className="w-full sm:w-auto sm:max-w-[220px] min-w-0 px-2.5 py-2 sm:py-1.5 rounded-lg text-xs bg-[#0C0F17] border border-[#263042] text-slate-200 outline-none focus:border-emerald-500/70"
          >
            <option value="">All Accounts</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.name}>
                {a.name}
              </option>
            ))}
          </select>

          <select
            value={filters.assetClass}
            onChange={(e) => onChangeFilters({ ...filters, assetClass: e.target.value })}
            className="w-full sm:w-auto min-w-0 px-2.5 py-2 sm:py-1.5 rounded-lg text-xs bg-[#0C0F17] border border-[#263042] text-slate-200 outline-none focus:border-emerald-500/70"
          >
            <option value="">All Asset Classes</option>
            {assetClassOptions.map((ac) => (
              <option key={ac} value={ac}>
                {ac}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => {
              setManualFocusHoldingId(null);
              setManualOpen(true);
            }}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-lg text-xs font-semibold bg-emerald-500 text-[#04130D] hover:bg-emerald-400 transition sm:ml-auto"
          >
            <Plus className="w-3.5 h-3.5" /> Manage Manual Holdings
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <label className="inline-flex items-center gap-1.5 text-slate-400 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={filters.includeExcluded}
              onChange={(e) => onChangeFilters({ ...filters, includeExcluded: e.target.checked })}
              className="accent-emerald-500 rounded"
            />
            Include excluded accounts
          </label>
          <div className="font-mono tabular-nums text-slate-400">
            {loading ? "..." : `${holdings.length} positions · ${formatMoney(data?.total_value, currency)}`}
          </div>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">{error}</div>
      )}

      {/* Holdings List */}
      <div className="rounded-xl overflow-hidden bg-[#121621] border border-[#1E2534]">
        {loading ? (
          <div className="p-8 text-center text-xs text-slate-500">Loading holdings...</div>
        ) : holdings.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500">No positions match these filters.</div>
        ) : (
          <div className="divide-y divide-[#1C2333]">
            {holdings.map((h, idx) => {
              const rowKey = `${h.account_id}:${h.symbol}:${h.id ?? idx}`;
              const isExpanded = Boolean(expandedLots[rowKey]);
              return (
                <div key={rowKey} className="px-3.5 sm:px-4 py-3 hover:bg-white/[0.02] transition space-y-1.5">
                  {/* Top Row: Symbol on left, Value + Gain on right */}
                  <div className="flex items-start justify-between gap-2 min-w-0">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs font-semibold font-mono text-slate-50">{h.symbol}</span>
                        {h.cash_equivalent && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-700/50 text-slate-300">Cash Eq</span>
                        )}
                        {!h.cash_equivalent && (
                          <button
                            type="button"
                            onClick={() => openTagEditor(h)}
                            className={`inline-flex items-center gap-1 text-[11px] px-1.5 py-0.5 rounded-md border transition ${
                              h.asset_class
                                ? "bg-sky-500/10 text-sky-300 border-sky-500/20 hover:bg-sky-500/20"
                                : "bg-[#0C0F17] text-slate-500 border-[#263042] hover:text-slate-300"
                            }`}
                          >
                            <Tag className="w-2.5 h-2.5" />
                            {h.asset_class ?? "Tag"}
                          </button>
                        )}
                        {h.region && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-violet-500/10 text-violet-300 border border-violet-500/20">
                            {h.region}
                          </span>
                        )}
                        {h.manual && (
                          <button
                            type="button"
                            onClick={() => {
                              setManualFocusHoldingId(h.id);
                              setManualOpen(true);
                            }}
                            className="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-300 border border-emerald-500/25 hover:bg-emerald-500/20 transition"
                            title="Edit manual holding"
                          >
                            <Pencil className="w-2.5 h-2.5" />
                            Manual · Edit
                          </button>
                        )}
                        {h.basis_estimated && (
                          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30">
                            Basis est.
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-slate-500 mt-0.5 truncate">
                        {h.account_name} · {h.description}
                      </div>
                    </div>

                    <div className="text-right font-mono tabular-nums shrink-0">
                      <div className="text-sm font-semibold text-slate-50">{formatMoney(h.value, currency)}</div>
                      {!h.cash_equivalent && (
                        <div
                          className={`text-[11px] sm:text-xs ${
                            h.gain === null
                              ? "text-slate-500"
                              : h.gain >= 0
                                ? "text-emerald-400"
                                : "text-rose-400"
                          }`}
                        >
                          {formatMoney(h.gain, currency, true)}
                          {h.gain_percent !== null && ` (${formatPercent(h.gain_percent)})`}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Metadata Row */}
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] font-mono tabular-nums text-slate-400">
                    <span>{formatUnits(h.units)} units</span>
                    {h.price !== null && <span>@ {formatMoney(h.price, currency)}</span>}
                    {!h.cash_equivalent && <span>Basis {formatMoney(h.cost_basis, currency)}</span>}
                    {h.acquired_date && <span>Acq {h.acquired_date}</span>}
                    {h.lot_count > 0 && (
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedLots((prev) => ({ ...prev, [rowKey]: !prev[rowKey] }))
                        }
                        className="inline-flex items-center gap-0.5 text-emerald-400 hover:text-emerald-300"
                      >
                        {isExpanded ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                        {h.lot_count} lot{h.lot_count === 1 ? "" : "s"}
                      </button>
                    )}
                  </div>

                  {/* Expanded Tax Lots */}
                  {isExpanded && h.lots && h.lots.length > 0 && (
                    <div className="mt-2.5 pl-3 border-l-2 border-[#263042] space-y-1 text-[11px] font-mono tabular-nums text-slate-400">
                      {h.lots.map((lot, li) => (
                        <div key={li} className="flex items-center justify-between gap-2">
                          <span>{lot.date ?? "Date unavailable"}</span>
                          <span>{formatUnits(lot.quantity)} units</span>
                          <span>Basis {formatMoney(lot.cost_basis, currency)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Manual Holdings Modal */}
      <ManualHoldingModal
        open={manualOpen}
        initialHoldingId={manualFocusHoldingId}
        onClose={() => {
          setManualOpen(false);
          setManualFocusHoldingId(null);
        }}
        onSaved={onDataChanged}
      />

      {/* Asset Tag Editor Modal */}
      {tagTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-xs p-3">
          <form
            onSubmit={handleSaveTag}
            className="w-full max-w-sm rounded-2xl bg-[#121621] border border-[#263042] p-4 space-y-3 text-xs shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-100">
                Classify <span className="font-mono text-emerald-400">{tagTarget.symbol}</span>
              </span>
              <button
                type="button"
                onClick={() => setTagTarget(null)}
                className="p-1 text-slate-400 hover:text-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-2">
              <input
                required
                list="asset-class-suggestions"
                value={tagClass}
                onChange={(e) => setTagClass(e.target.value)}
                placeholder="Asset class (e.g. US Equity)"
                className="w-full px-2.5 py-2 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
              />
              <datalist id="asset-class-suggestions">
                {ASSET_CLASS_SUGGESTIONS.map((s) => (
                  <option key={s} value={s} />
                ))}
              </datalist>
              <input
                value={tagRegion}
                onChange={(e) => setTagRegion(e.target.value)}
                placeholder="Region (optional, e.g. US, Japan, Global)"
                className="w-full px-2.5 py-2 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
              />
              <input
                value={tagTheme}
                onChange={(e) => setTagTheme(e.target.value)}
                placeholder="Theme / Sector (optional, e.g. Broad Index)"
                className="w-full px-2.5 py-2 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
              />
            </div>

            <div className="flex items-center justify-between pt-1">
              {tagTarget.asset_class ? (
                <button
                  type="button"
                  disabled={tagBusy}
                  onClick={() => void handleDeleteTag(tagTarget.symbol)}
                  className="text-rose-400 hover:text-rose-300"
                >
                  Remove tag
                </button>
              ) : (
                <span />
              )}
              <button
                type="submit"
                disabled={tagBusy || !tagClass.trim()}
                className="px-3.5 py-1.5 rounded-lg font-semibold bg-emerald-500 text-[#04130D] hover:bg-emerald-400 disabled:opacity-50"
              >
                Save Tag
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
