import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { formatMoney, formatPercent, formatShare } from "../format";
import type { AllocationResponse, Currency } from "../types";

const PALETTE = [
  "#10B981", // emerald
  "#38BDF8", // sky
  "#A78BFA", // violet
  "#F59E0B", // amber
  "#FB7185", // rose
  "#2DD4BF", // teal
  "#60A5FA", // blue
  "#C084FC", // purple
  "#FBBF24", // yellow
  "#34D399", // emerald-400
];

interface AllocationDonutProps {
  allocation: AllocationResponse;
  currency: Currency;
  onSelectSymbol?: (symbol: string) => void;
}

export function AllocationDonut({ allocation, currency, onSelectSymbol }: AllocationDonutProps) {
  const [hovered, setHovered] = useState<number | null>(null);
  const [selected, setSelected] = useState<number | null>(null);

  const active = hovered ?? selected;
  const rows = allocation.rows;
  const totalUsd = allocation.total_usd;
  const activeRow = active !== null ? rows[active] ?? null : null;

  if (!allocation.chartable || rows.length === 0) {
    return (
      <div className="py-8 text-center text-xs text-slate-500">
        {rows.length ? "Donut unavailable for non-positive weights." : "No holdings available to chart."}
      </div>
    );
  }

  const radius = 92;
  const circumference = 2 * Math.PI * radius;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
      {/* SVG Donut + Fixed-Height Inspector */}
      <div className="lg:col-span-5 flex flex-col items-center">
        <div className="relative w-56 h-56 shrink-0">
          <svg
            viewBox="0 0 240 240"
            className="w-full h-full select-none"
            role="group"
            aria-label="Portfolio allocation donut"
            onPointerLeave={(e) => {
              if (e.pointerType === "mouse") setHovered(null);
            }}
          >
            <circle cx="120" cy="120" r={radius} fill="none" stroke="#182030" strokeWidth="26" />
            {rows.map((slice, i) => {
              const offset = rows
                .slice(0, i)
                .reduce((sum, prior) => sum + (prior.amount_usd / totalUsd) * circumference, 0);
              const color = slice.is_cash ? "#64748B" : PALETTE[i % PALETTE.length];
              const isFocused = active === i;

              return (
                <g
                  key={slice.key}
                  className="cursor-pointer transition-opacity duration-150 outline-none"
                  tabIndex={0}
                  role="button"
                  aria-pressed={selected === i}
                  onPointerEnter={(e) => {
                    if (e.pointerType === "mouse") setHovered(i);
                  }}
                  onClick={() => setSelected((prev) => (prev === i ? null : i))}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelected((prev) => (prev === i ? null : i));
                    } else if (e.key === "Escape") {
                      setSelected(null);
                      setHovered(null);
                    }
                  }}
                  style={{ opacity: active === null || isFocused ? 1 : 0.28 }}
                >
                  {slice.segments.map((part, j) => {
                    const length = (part.amount_usd / totalUsd) * circumference;
                    const gap =
                      j === slice.segments.length - 1 && rows.length > 1
                        ? Math.min(2.5, length * 0.12)
                        : 0;
                    const start =
                      offset +
                      slice.segments
                        .slice(0, j)
                        .reduce((sum, p) => sum + (p.amount_usd / totalUsd) * circumference, 0);
                    return (
                      <circle
                        key={`${part.kind}-${j}`}
                        cx="120"
                        cy="120"
                        r={radius}
                        fill="none"
                        stroke={color}
                        strokeOpacity={part.kind === "basis" ? 0.52 : 1}
                        strokeWidth={26}
                        strokeDasharray={`${Math.max(0, length - gap)} ${circumference - Math.max(0, length - gap)}`}
                        strokeDashoffset={-start}
                        transform="rotate(-90 120 120)"
                      />
                    );
                  })}
                </g>
              );
            })}
          </svg>

          <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none text-center px-6">
            <span className="text-[11px] uppercase tracking-wider text-slate-400 truncate max-w-full">
              {activeRow ? activeRow.symbol : "Total"}
            </span>
            {activeRow && (
              <span className="text-lg font-semibold font-mono tabular-nums text-slate-50 leading-tight mt-0.5">
                {formatShare(activeRow.percent)}
              </span>
            )}
            <span
              className={`font-mono tabular-nums truncate max-w-full ${
                activeRow ? "text-xs text-slate-300 mt-0.5" : "text-base font-semibold text-slate-50 mt-1"
              }`}
            >
              {formatMoney(activeRow ? activeRow.amount : allocation.total, currency)}
            </span>
          </div>
        </div>

        {/* Legend for split arcs */}
        <div className="flex items-center gap-4 text-[11px] text-slate-500 mt-1">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500/50" />
            Cost basis
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500" />
            Unrealized gain
          </span>
        </div>

        {/* Always-mounted Fixed-Height Inspector Box */}
        <div className="w-full mt-3 p-3 rounded-lg bg-[#0C0F17] border border-[#1C2333] text-xs min-h-[124px] flex flex-col justify-center">
          {activeRow ? (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="font-semibold text-slate-100 truncate">{activeRow.symbol}</span>
                  {activeRow.asset_class && !activeRow.is_cash && (
                    <span className="px-1.5 py-0.5 rounded bg-sky-500/10 text-sky-300 border border-sky-500/20 text-[11px] shrink-0">
                      {activeRow.asset_class}
                    </span>
                  )}
                </div>
                <span className="font-mono tabular-nums font-semibold text-slate-50 shrink-0">
                  {formatMoney(activeRow.amount, currency)}
                </span>
              </div>

              {!activeRow.is_cash ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 sm:gap-2 pt-1.5 border-t border-[#181E2A] font-mono tabular-nums">
                  <div className="flex items-center justify-between sm:block">
                    <div className="text-[11px] text-slate-500">
                      Basis{activeRow.basis_estimated ? " (est.)" : ""}
                    </div>
                    <div className="text-slate-300">{formatMoney(activeRow.cost_basis, currency)}</div>
                  </div>
                  <div className="flex items-center justify-between sm:block sm:text-right">
                    <div className="text-[11px] text-slate-500">Unrealized G/L</div>
                    <div
                      className={
                        activeRow.gain === null
                          ? "text-slate-500"
                          : activeRow.gain >= 0
                            ? "text-emerald-400"
                            : "text-rose-400"
                      }
                    >
                      {formatMoney(activeRow.gain, currency, true)}{" "}
                      {activeRow.gain_percent !== null && `(${formatPercent(activeRow.gain_percent)})`}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="text-slate-500 pt-1 border-t border-[#181E2A]">Cash and cash equivalents</div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
                {activeRow.basis_estimated ? (
                  <span className="text-[11px] text-amber-300/90 leading-snug">
                    {formatMoney(activeRow.missing_basis_value, currency)} missing basis (break-even)
                  </span>
                ) : (
                  <span />
                )}
                {onSelectSymbol && allocation.group_by === "symbol" && !activeRow.is_cash && (
                  <button
                    type="button"
                    onClick={() => onSelectSymbol(activeRow.symbol)}
                    className="inline-flex items-center gap-1 text-[11px] text-emerald-400 hover:text-emerald-300 shrink-0"
                  >
                    Inspect <ArrowRight className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>
          ) : (
            <div className="text-center text-slate-500 space-y-1">
              <div>Tap or hover a slice to inspect cost basis &amp; gain.</div>
              {allocation.concentration.top_3_pct !== null && (
                <div className="font-mono text-[11px] text-slate-400">
                  Top 1: {allocation.concentration.top_1_pct}% · Top 3: {allocation.concentration.top_3_pct}% · Top 5:{" "}
                  {allocation.concentration.top_5_pct}%
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Ranked Breakdown List (touch taps select cleanly; mouse hovers preview) */}
      <div className="lg:col-span-7 divide-y divide-[#1C2333] max-h-96 overflow-y-auto pr-0.5">
        {rows.map((row, i) => {
          const color = row.is_cash ? "#64748B" : PALETTE[i % PALETTE.length];
          const isFocused = active === i;
          return (
            <button
              key={row.key}
              type="button"
              onPointerEnter={(e) => {
                if (e.pointerType === "mouse") setHovered(i);
              }}
              onPointerLeave={(e) => {
                if (e.pointerType === "mouse") setHovered(null);
              }}
              onClick={() => setSelected((prev) => (prev === i ? null : i))}
              className={`w-full text-left flex items-center justify-between gap-2 py-2 px-2 rounded-lg transition ${
                isFocused ? "bg-white/[0.05]" : "hover:bg-white/[0.02]"
              }`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <span className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ backgroundColor: color }} />
                <span className="text-xs font-medium text-slate-100 truncate">{row.symbol}</span>
                {row.asset_class && allocation.group_by === "symbol" && !row.is_cash && (
                  <span className="hidden sm:inline text-[11px] px-1.5 py-0.5 rounded bg-sky-500/10 text-sky-300 border border-sky-500/20 shrink-0">
                    {row.asset_class}
                  </span>
                )}
                {row.basis_estimated && (
                  <span className="text-[10px] font-mono px-1 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/25 shrink-0">
                    est
                  </span>
                )}
              </div>

              <div className="flex items-center gap-2.5 font-mono tabular-nums shrink-0 text-right">
                {!row.is_cash && row.gain_percent !== null && (
                  <span
                    className={`hidden sm:inline text-xs ${
                      row.gain_percent >= 0 ? "text-emerald-400" : "text-rose-400"
                    }`}
                  >
                    {formatPercent(row.gain_percent)}
                  </span>
                )}
                <span className="text-xs font-semibold text-slate-100">{formatMoney(row.amount, currency)}</span>
                <span className="text-[11px] text-slate-400 w-10 sm:w-12">{formatShare(row.percent)}</span>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
