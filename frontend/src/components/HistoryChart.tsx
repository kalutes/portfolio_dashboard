import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { fetchHistoricalSnapshot } from "../api";
import {
  formatIsoDateLabel,
  formatMoney,
  formatMoneyCompact,
  formatPercent,
  formatUnits,
  methodLabel,
} from "../format";
import type { Currency, HistoricalSnapshot, HistoryResponse } from "../types";

interface HistoryChartProps {
  history: HistoryResponse | null;
  currency: Currency;
}

type RangeKey = "1Y" | "5Y" | "All";

export function HistoryChart({ history, currency }: HistoryChartProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [width, setWidth] = useState(720);
  const [range, setRange] = useState<RangeKey>("1Y");
  const [selectedDay, setSelectedDay] = useState<string>("");
  const [showHoldings, setShowHoldings] = useState(false);
  const [snapshot, setSnapshot] = useState<HistoricalSnapshot | null>(null);
  const [snapLoading, setSnapLoading] = useState(false);
  const [snapError, setSnapError] = useState<string | null>(null);

  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const obs = new ResizeObserver(([entry]) => {
      setWidth(Math.max(260, Math.round(entry.contentRect.width)));
    });
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  const allPoints = history?.points ?? [];
  const latestDay = allPoints.length > 0 ? allPoints[allPoints.length - 1].day : "";

  const points = useMemo(() => {
    if (!allPoints.length) return [];
    if (range === "All") return allPoints;
    const endMs = Date.parse(`${latestDay}T00:00:00Z`);
    const days = range === "1Y" ? 365 : 365 * 5;
    const cutoff = endMs - days * 86400_000;
    const filtered = allPoints.filter((p) => Date.parse(`${p.day}T00:00:00Z`) >= cutoff);
    return filtered.length ? filtered : allPoints;
  }, [allPoints, latestDay, range]);

  const activeDay = useMemo(() => {
    if (selectedDay && points.some((p) => p.day === selectedDay)) return selectedDay;
    return points.length > 0 ? points[points.length - 1].day : "";
  }, [points, selectedDay]);

  const activeIndex = useMemo(() => {
    const idx = points.findIndex((p) => p.day === activeDay);
    return idx >= 0 ? idx : Math.max(0, points.length - 1);
  }, [points, activeDay]);

  const activePoint = points[activeIndex] ?? null;

  useEffect(() => {
    if (!showHoldings || !activeDay) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSnapLoading(true);
      setSnapError(null);
      try {
        const res = await fetchHistoricalSnapshot(activeDay, currency, controller.signal);
        if (!controller.signal.aborted) setSnapshot(res);
      } catch (err) {
        if (!controller.signal.aborted) {
          setSnapError(err instanceof Error ? err.message : "Failed to load historical holdings");
        }
      } finally {
        if (!controller.signal.aborted) setSnapLoading(false);
      }
    }, 150);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [showHoldings, activeDay, currency]);

  if (!points.length || !activePoint) {
    return (
      <div className="p-4 rounded-xl bg-[#121621] border border-[#1E2534] text-xs text-slate-500 text-center py-8">
        No historical valuation data recorded yet.
      </div>
    );
  }

  const startVal = points[0].known;
  const endVal = points[points.length - 1].known;
  const rangeDelta = endVal - startVal;
  const rangePct = startVal > 0 ? (rangeDelta / startVal) * 100 : null;

  const padLeft = 52;
  const padRight = 10;
  const plotW = Math.max(120, width - padLeft - padRight);
  const plotTop = 16;
  const plotBottom = 192;
  const plotH = plotBottom - plotTop;

  const minVal = Math.min(0, ...points.map((p) => p.known));
  const maxVal = Math.max(...points.map((p) => p.known), minVal + 1) * 1.05;
  const xAt = (i: number) => padLeft + (i / Math.max(1, points.length - 1)) * plotW;
  const yAt = (v: number) => plotBottom - ((v - minVal) / (maxVal - minVal)) * plotH;

  let pricedPath = "";
  let connected = false;
  for (let i = 0; i < points.length; i++) {
    const p = points[i];
    if (p.total === null) {
      connected = false;
      continue;
    }
    pricedPath += `${connected ? "L" : "M"}${xAt(i).toFixed(1)},${yAt(p.total).toFixed(1)} `;
    connected = true;
  }

  const knownPath = points
    .map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.known).toFixed(1)}`)
    .join(" ");

  const areaPath = `${knownPath} L${xAt(points.length - 1).toFixed(1)},${plotBottom} L${xAt(0).toFixed(1)},${plotBottom} Z`;

  function pickFromPointer(clientX: number, rect: DOMRect) {
    const svgX = ((clientX - rect.left) / rect.width) * width;
    const ratio = (svgX - padLeft) / plotW;
    const idx = Math.max(0, Math.min(points.length - 1, Math.round(ratio * (points.length - 1))));
    setSelectedDay(points[idx].day);
  }

  return (
    <div className="p-4 rounded-xl bg-[#121621] border border-[#1E2534] space-y-3">
      {/* Row 1: Title + Range Selector (fixed 1 line) */}
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Portfolio History</h2>
        <div className="inline-flex rounded-lg p-0.5 bg-[#0C0F17] border border-[#263042] text-xs font-mono shrink-0">
          {(["1Y", "5Y", "All"] as const).map((r) => (
            <button
              key={r}
              type="button"
              onClick={() => {
                setRange(r);
                setSelectedDay(latestDay);
              }}
              className={`px-2.5 py-1 rounded-md transition ${
                range === r ? "bg-emerald-500 text-[#04130D] font-semibold" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              {r}
            </button>
          ))}
        </div>
      </div>

      {/* Row 2 & 3: Fixed vertical stack so value/date/delta NEVER wrap or shift the chart below */}
      <div className="space-y-0.5">
        <div className="flex items-baseline justify-between gap-2 min-w-0">
          <span className="text-xl font-semibold font-mono tabular-nums text-slate-50 truncate">
            {formatMoney(activePoint.known, currency)}
          </span>
          <span className="text-xs font-mono text-slate-400 shrink-0">{formatIsoDateLabel(activePoint.day)}</span>
        </div>
        <div className="text-xs font-mono tabular-nums truncate h-4">
          {rangePct !== null ? (
            <span className={rangeDelta >= 0 ? "text-emerald-400" : "text-rose-400"}>
              {range}: {formatMoney(rangeDelta, currency, true)} ({formatPercent(rangePct)})
            </span>
          ) : (
            <span className="text-slate-500">&nbsp;</span>
          )}
        </div>
      </div>

      {/* Interactive SVG Chart */}
      <svg
        ref={svgRef}
        viewBox={`0 0 ${width} 214`}
        className="w-full h-52 select-none touch-none cursor-crosshair"
        role="img"
        aria-label="Historical portfolio valuation chart"
        onPointerMove={(e) => {
          if (e.pointerType !== "mouse" && e.buttons === 0) return;
          pickFromPointer(e.clientX, e.currentTarget.getBoundingClientRect());
        }}
        onPointerDown={(e) => pickFromPointer(e.clientX, e.currentTarget.getBoundingClientRect())}
      >
        <defs>
          <linearGradient id="pf-area-grad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#10B981" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#10B981" stopOpacity="0.0" />
          </linearGradient>
        </defs>

        {[0, 0.5, 1].map((frac) => {
          const val = minVal + (maxVal - minVal) * frac;
          const y = yAt(val);
          return (
            <g key={frac}>
              <line x1={padLeft} x2={width - padRight} y1={y} y2={y} stroke="#1C2333" strokeWidth="1" />
              <text x={padLeft - 6} y={y + 4} textAnchor="end" fill="#64748B" fontSize="10" fontFamily="monospace">
                {formatMoneyCompact(val, currency)}
              </text>
            </g>
          );
        })}

        <path d={areaPath} fill="url(#pf-area-grad)" />
        <path
          d={knownPath}
          fill="none"
          stroke="#64748B"
          strokeWidth="1.25"
          strokeDasharray="3 3"
          vectorEffect="non-scaling-stroke"
        />
        {pricedPath && (
          <path
            d={pricedPath}
            fill="none"
            stroke="#10B981"
            strokeWidth="2"
            vectorEffect="non-scaling-stroke"
          />
        )}

        <line
          x1={xAt(activeIndex)}
          x2={xAt(activeIndex)}
          y1={plotTop}
          y2={plotBottom}
          stroke="#334155"
          strokeDasharray="3 3"
        />
        <circle cx={xAt(activeIndex)} cy={yAt(activePoint.known)} r="4" fill="#10B981" stroke="#0B0D12" strokeWidth="1.5" />

        <text x={padLeft} y="209" fill="#64748B" fontSize="10" fontFamily="monospace">
          {points[0].day}
        </text>
        <text x={width - padRight} y="209" textAnchor="end" fill="#64748B" fontSize="10" fontFamily="monospace">
          {latestDay}
        </text>
      </svg>

      {/* Keyboard / Mobile Scrubber (always fixed directly below SVG; nothing above it changes height) */}
      <input
        type="range"
        aria-label="Inspect historical date"
        min={0}
        max={Math.max(0, points.length - 1)}
        value={activeIndex}
        onChange={(e) => setSelectedDay(points[Number(e.target.value)].day)}
        className="w-full accent-emerald-500 h-2 bg-[#1C2333] rounded-lg cursor-pointer"
      />

      {/* Status Pills BELOW slider in single-line scrollable strip (never shifts slider on mobile!) */}
      <div className="flex items-center justify-between gap-2 pt-1 border-t border-[#1C2333]">
        <div className="flex items-center gap-1.5 text-[11px] overflow-x-auto whitespace-nowrap min-w-0 py-0.5">
          {activePoint.missing === 0 && activePoint.estimated === 0 && !activePoint.stale ? (
            <span className="px-2 py-0.5 rounded-md bg-emerald-500/10 text-emerald-300/90 border border-emerald-500/20 shrink-0">
              Full valuation
            </span>
          ) : (
            <>
              {activePoint.missing > 0 && (
                <span className="px-2 py-0.5 rounded-md bg-amber-500/15 text-amber-300 border border-amber-500/30 shrink-0">
                  Partial ({activePoint.missing} unpriced)
                </span>
              )}
              {activePoint.estimated > 0 && (
                <span className="px-2 py-0.5 rounded-md bg-sky-500/10 text-sky-300 border border-sky-500/20 shrink-0">
                  {activePoint.estimated} est.
                </span>
              )}
              {activePoint.stale && (
                <span className="px-2 py-0.5 rounded-md bg-amber-500/10 text-amber-300 border border-amber-500/20 shrink-0">
                  Stale
                </span>
              )}
            </>
          )}
        </div>

        <input
          type="date"
          aria-label="Jump to date"
          min={allPoints[0].day}
          max={latestDay}
          value={activePoint.day}
          onChange={(e) => {
            const target = e.target.value;
            if (allPoints.some((p) => p.day === target)) {
              setRange("All");
              setSelectedDay(target);
            }
          }}
          className="px-2 py-1 rounded-lg text-xs font-mono bg-[#0C0F17] border border-[#263042] text-slate-300 outline-none focus:border-emerald-500/70 shrink-0"
        />
      </div>

      {/* Toggleable Historical Day Holdings Breakdown */}
      <div>
        <button
          type="button"
          onClick={() => setShowHoldings((v) => !v)}
          className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-emerald-400 transition"
        >
          {showHoldings ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          Holdings on {formatIsoDateLabel(activePoint.day)}
        </button>

        {showHoldings && (
          <div className="mt-2.5">
            {snapError ? (
              <div className="text-xs text-rose-400 py-2">{snapError}</div>
            ) : snapshot && snapshot.holdings.length > 0 ? (
              <div
                className={`overflow-x-auto max-h-64 overflow-y-auto rounded-lg border border-[#1C2333] bg-[#0C0F17] transition-opacity ${
                  snapLoading && snapshot.day !== activePoint.day ? "opacity-50" : "opacity-100"
                }`}
              >
                <table className="w-full text-xs">
                  <thead className="sticky top-0 bg-[#0F1219] border-b border-[#1C2333] text-slate-500">
                    <tr>
                      <th className="text-left py-2 px-3 font-medium">Holding</th>
                      <th className="text-right py-2 px-3 font-medium">Units</th>
                      <th className="text-right py-2 px-3 font-medium">Value</th>
                      <th className="hidden sm:table-cell text-right py-2 px-3 font-medium">Method</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#181E2A]">
                    {snapshot.holdings.map((h) => (
                      <tr key={`${h.symbol}-${h.method}`} className="hover:bg-white/[0.02]">
                        <td className="py-1.5 px-3 font-medium text-slate-200">{h.symbol.replaceAll("_", " ")}</td>
                        <td className="py-1.5 px-3 text-right font-mono tabular-nums text-slate-400">
                          {formatUnits(h.quantity)}
                        </td>
                        <td className="py-1.5 px-3 text-right font-mono tabular-nums text-slate-100">
                          {h.value === null ? <span className="text-amber-300">Unpriced</span> : formatMoney(h.value, currency)}
                        </td>
                        <td className="hidden sm:table-cell py-1.5 px-3 text-right text-slate-500">
                          {methodLabel(h.method)}
                          {h.previous ? ` · ${h.previous}` : ""}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="text-xs text-slate-500 py-2">
                {snapLoading ? "Loading holdings..." : "No holdings recorded for this date."}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
