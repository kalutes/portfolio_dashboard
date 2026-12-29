import { type FormEvent, useState } from "react";
import { CheckCircle2, RefreshCw, RotateCcw, ShieldAlert, Trash2 } from "lucide-react";
import {
  deleteExclusion,
  deleteTradeLink,
  replayTrades,
  triggerAllSync,
  triggerFxSync,
  triggerQuotesSync,
  triggerSnapshotSync,
  triggerTradeSync,
  upsertExclusion,
  upsertTradeLink,
} from "../api";
import { formatShortDateTime } from "../format";
import type { SyncHealth } from "../types";

interface SyncSettingsViewProps {
  syncHealth: SyncHealth | null;
  onDataChanged: () => void;
}

export function SyncSettingsView({ syncHealth, onDataChanged }: SyncSettingsViewProps) {
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Exclusion form
  const [exclAccountId, setExclAccountId] = useState("");
  const [exclReason, setExclReason] = useState("");

  // Trade link form
  const [linkAcctId, setLinkAcctId] = useState("");
  const [linkAcctName, setLinkAcctName] = useState("");
  const [linkInst, setLinkInst] = useState("");
  const [linkCovered, setLinkCovered] = useState("");

  async function runAction(id: string, fn: () => Promise<string>) {
    setBusyAction(id);
    setBanner(null);
    try {
      const msg = await fn();
      setBanner({ kind: "ok", text: msg });
      onDataChanged();
    } catch (err) {
      setBanner({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSaveExclusion(e: FormEvent) {
    e.preventDefault();
    if (!exclAccountId.trim() || !exclReason.trim()) return;
    await runAction("excl-save", async () => {
      await upsertExclusion(exclAccountId.trim(), exclReason.trim());
      setExclAccountId("");
      setExclReason("");
      return "Account exclusion saved.";
    });
  }

  async function handleSaveTradeLink(e: FormEvent) {
    e.preventDefault();
    if (!linkAcctId || !linkAcctName || !linkInst || !linkCovered) return;
    await runAction("link-save", async () => {
      await upsertTradeLink({
        account_id: linkAcctId,
        account: linkAcctName,
        institution: linkInst,
        covered_through: linkCovered,
      });
      setLinkAcctId("");
      setLinkAcctName("");
      setLinkInst("");
      setLinkCovered("");
      return "Trade account link saved. Click Replay to re-evaluate review queue.";
    });
  }

  const stReady = Boolean(syncHealth?.snaptrade_configured);

  return (
    <div className="space-y-4">
      {banner && (
        <div
          className={`p-3 rounded-xl text-xs border ${
            banner.kind === "ok"
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
              : "bg-rose-500/10 border-rose-500/30 text-rose-300"
          }`}
        >
          {banner.text}
        </div>
      )}

      {/* Sources Panel (mirrors Cashflow StatementsSyncView Sources) */}
      <div className="rounded-xl bg-[#121621] border border-[#1E2534] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1E2534] flex items-center justify-between gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">Sources</h2>
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={() =>
              void runAction("sync-all", async () => {
                await triggerAllSync();
                return "Full sync finished.";
              })
            }
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold bg-emerald-500 text-[#04130D] hover:bg-emerald-400 disabled:opacity-40 transition"
          >
            <RefreshCw className={`w-3 h-3 ${busyAction === "sync-all" ? "animate-spin" : ""}`} />
            Sync All
          </button>
        </div>

        <div className="divide-y divide-[#1C2333]">
          {/* SnapTrade Row */}
          <div className="px-4 py-3 flex flex-wrap items-center justify-between gap-2">
            <div className="space-y-1">
              <div className="flex items-center gap-2.5 text-xs">
                <span className={`w-2 h-2 rounded-full ${stReady ? "bg-emerald-400" : "bg-amber-400"}`} />
                <span className="font-medium text-slate-100">SnapTrade</span>
                <span className="font-mono text-slate-500">
                  {syncHealth?.last_portfolio_sync
                    ? `Last: ${formatShortDateTime(syncHealth.last_portfolio_sync)}`
                    : "Not synced"}
                </span>
              </div>
              {syncHealth && syncHealth.connections.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pl-4">
                  {syncHealth.connections.map((c, i) => (
                    <span
                      key={`${c.id}-${i}`}
                      className={`text-[11px] px-2 py-0.5 rounded-md border ${
                        c.status === "Connected"
                          ? "bg-emerald-500/10 text-emerald-300 border-emerald-500/20"
                          : "bg-amber-500/15 text-amber-300 border-amber-500/30"
                      }`}
                    >
                      {c.name} · {c.status}
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={busyAction !== null || !stReady}
                onClick={() =>
                  void runAction("st-snap", async () => {
                    const res = await triggerSnapshotSync();
                    return res.summary || "Portfolio snapshot synced.";
                  })
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#1E293B] border border-[#334155] text-slate-100 hover:bg-[#273549] disabled:opacity-40 transition"
              >
                <RefreshCw className={`w-3 h-3 ${busyAction === "st-snap" ? "animate-spin" : ""}`} />
                Snapshot
              </button>
              <button
                type="button"
                disabled={busyAction !== null || !stReady}
                onClick={() =>
                  void runAction("st-trades", async () => {
                    const res = await triggerTradeSync();
                    return res.summary || "Trades synced.";
                  })
                }
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#1E293B] border border-[#334155] text-slate-100 hover:bg-[#273549] disabled:opacity-40 transition"
              >
                <RefreshCw className={`w-3 h-3 ${busyAction === "st-trades" ? "animate-spin" : ""}`} />
                Trades
              </button>
            </div>
          </div>

          {/* Yahoo Manual Quotes Row */}
          <div className="px-4 py-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 text-xs">
              <span className="w-2 h-2 rounded-full bg-emerald-400" />
              <span className="font-medium text-slate-100">Yahoo Quotes</span>
              <span className="font-mono text-slate-500">Manual holdings</span>
            </div>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() =>
                void runAction("yahoo", async () => {
                  await triggerQuotesSync();
                  return "Manual quotes refreshed.";
                })
              }
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#1E293B] border border-[#334155] text-slate-100 hover:bg-[#273549] disabled:opacity-40 transition"
            >
              <RefreshCw className={`w-3 h-3 ${busyAction === "yahoo" ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>

          {/* FX Rates Row */}
          <div className="px-4 py-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 text-xs">
              <span className={`w-2 h-2 rounded-full ${syncHealth?.fx_latest_rate ? "bg-emerald-400" : "bg-amber-400"}`} />
              <span className="font-medium text-slate-100">FX Rates</span>
              <span className="font-mono text-slate-500">
                USD/JPY{" "}
                {syncHealth?.fx_latest_rate
                  ? `${syncHealth.fx_latest_rate.toFixed(2)} (${syncHealth.fx_latest_date})`
                  : "Not synced"}
              </span>
            </div>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() =>
                void runAction("fx", async () => {
                  const res = await triggerFxSync();
                  return res.summary || "FX rates synced.";
                })
              }
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-[#1E293B] border border-[#334155] text-slate-100 hover:bg-[#273549] disabled:opacity-40 transition"
            >
              <RefreshCw className={`w-3 h-3 ${busyAction === "fx" ? "animate-spin" : ""}`} />
              Sync
            </button>
          </div>
        </div>
      </div>

      {/* Account Exclusions */}
      <details className="p-4 rounded-xl bg-[#121621] border border-[#1E2534] text-xs" open={Boolean(syncHealth?.exclusions.length)}>
        <summary className="cursor-pointer font-semibold uppercase tracking-wider text-slate-400 select-none">
          Account Exclusions ({syncHealth?.exclusions.length ?? 0})
        </summary>
        <div className="mt-3 space-y-3">
          {syncHealth && syncHealth.exclusions.length > 0 && (
            <div className="space-y-1.5">
              {syncHealth.exclusions.map((e) => {
                const acct = syncHealth.brokerage_accounts.find((a) => a.id === e.accountId);
                return (
                  <div
                    key={e.accountId}
                    className="flex items-center justify-between gap-2 p-2.5 rounded-lg bg-[#0C0F17] border border-[#1C2333]"
                  >
                    <div className="min-w-0">
                      <div className="font-medium text-slate-100 truncate">
                        {acct ? `${acct.institution} · ${acct.name}` : e.accountId}
                      </div>
                      <div className="text-slate-400 mt-0.5">{e.reason}</div>
                    </div>
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() =>
                        void runAction(`excl-del-${e.accountId}`, async () => {
                          await deleteExclusion(e.accountId);
                          return "Account exclusion removed.";
                        })
                      }
                      className="p-1.5 text-slate-500 hover:text-rose-400 shrink-0"
                      title="Remove exclusion"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                );
              })}
            </div>
          )}

          <form onSubmit={handleSaveExclusion} className="grid grid-cols-1 sm:grid-cols-12 gap-2">
            <select
              value={exclAccountId}
              onChange={(e) => setExclAccountId(e.target.value)}
              className="w-full min-w-0 sm:col-span-5 px-2.5 py-2 sm:py-1.5 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-200 outline-none focus:border-emerald-500/70"
            >
              <option value="">Select brokerage account...</option>
              {(syncHealth?.brokerage_accounts ?? []).map((a) => (
                <option key={a.id} value={a.id}>
                  {a.institution} · {a.name} {a.suffix ? `(••${a.suffix})` : ""}
                </option>
              ))}
            </select>
            <input
              value={exclReason}
              onChange={(e) => setExclReason(e.target.value)}
              placeholder="Reason (e.g. Duplicate holdings)"
              className="w-full min-w-0 sm:col-span-5 px-2.5 py-2 sm:py-1.5 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
            />
            <button
              type="submit"
              disabled={busyAction !== null || !exclAccountId || !exclReason.trim()}
              className="w-full sm:col-span-2 px-3 py-2 sm:py-1.5 rounded-lg font-semibold bg-emerald-500 text-[#04130D] hover:bg-emerald-400 disabled:opacity-40"
            >
              Exclude
            </button>
          </form>
        </div>
      </details>

      {/* Trade Account Links & Review Queue */}
      <details className="p-4 rounded-xl bg-[#121621] border border-[#1E2534] text-xs">
        <summary className="cursor-pointer font-semibold uppercase tracking-wider text-slate-400 select-none flex items-center justify-between">
          <span>
            Trade Links &amp; Activity Review Queue
            {syncHealth && syncHealth.pending_review_count > 0 && (
              <span className="ml-2 font-mono px-1.5 py-0.5 rounded bg-slate-700/60 text-slate-300 border border-slate-600/50">
                {syncHealth.pending_review_count} held back
              </span>
            )}
          </span>
        </summary>

        <div className="mt-3 space-y-3">
          <p className="text-slate-400 leading-relaxed">
            When daily SnapTrade activity sync encounters a trade inside your already-imported historical date range
            that doesn&apos;t match an imported record 1:1 (or an unsupported/incomplete activity), it holds it here
            instead of risking duplicate trades in your ledger.
          </p>
          {/* Links */}
          <div className="flex items-center justify-between">
            <span className="text-slate-400 font-medium">Account Links ({syncHealth?.trade_account_links.length ?? 0})</span>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() =>
                void runAction("replay", async () => {
                  const res = await replayTrades();
                  return `Replayed: +${res.added} added, ${res.matched} matched, ${res.review} review.`;
                })
              }
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-300 hover:border-slate-500"
            >
              <RotateCcw className="w-3 h-3" /> Replay Saved Activities
            </button>
          </div>

          {syncHealth && syncHealth.trade_account_links.length > 0 && (
            <div className="space-y-1.5">
              {syncHealth.trade_account_links.map((l) => (
                <div
                  key={l.accountId}
                  className="flex items-center justify-between gap-2 p-2.5 rounded-lg bg-[#0C0F17] border border-[#1C2333]"
                >
                  <div>
                    <span className="font-medium text-slate-100">
                      {l.institution} · {l.account}
                    </span>
                    <span className="ml-2 font-mono text-slate-500">through {l.coveredThrough}</span>
                  </div>
                  <button
                    type="button"
                    disabled={busyAction !== null}
                    onClick={() =>
                      void runAction(`link-del-${l.accountId}`, async () => {
                        await deleteTradeLink(l.accountId);
                        return "Trade link removed.";
                      })
                    }
                    className="p-1 text-slate-500 hover:text-rose-400"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}

          <form onSubmit={handleSaveTradeLink} className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <select
              value={linkAcctId}
              onChange={(e) => setLinkAcctId(e.target.value)}
              className="w-full min-w-0 px-2.5 py-2 sm:py-1.5 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-200 outline-none focus:border-emerald-500/70"
            >
              <option value="">Brokerage account...</option>
              {(syncHealth?.brokerage_accounts ?? []).map((a) => (
                <option key={a.id} value={a.id}>
                  {a.institution} · {a.name}
                </option>
              ))}
            </select>
            <input
              type="date"
              value={linkCovered}
              onChange={(e) => setLinkCovered(e.target.value)}
              title="Imported coverage cutoff (YYYY-MM-DD)"
              className="w-full min-w-0 px-2.5 py-2 sm:py-1.5 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
            />
            <input
              value={linkInst}
              onChange={(e) => setLinkInst(e.target.value)}
              placeholder="Imported institution label"
              className="w-full min-w-0 px-2.5 py-2 sm:py-1.5 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
            />
            <div className="flex gap-2 min-w-0">
              <input
                value={linkAcctName}
                onChange={(e) => setLinkAcctName(e.target.value)}
                placeholder="Imported account label"
                className="flex-1 min-w-0 px-2.5 py-2 sm:py-1.5 rounded-lg bg-[#0C0F17] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
              />
              <button
                type="submit"
                disabled={busyAction !== null || !linkAcctId || !linkAcctName || !linkInst || !linkCovered}
                className="px-3 py-2 sm:py-1.5 rounded-lg font-semibold bg-emerald-500 text-[#04130D] hover:bg-emerald-400 disabled:opacity-40 shrink-0"
              >
                Link
              </button>
            </div>
          </form>

          {/* Review Queue List */}
          {syncHealth && syncHealth.review_queue.length > 0 && (
            <div className="pt-2 border-t border-[#1C2333] space-y-1.5 max-h-64 overflow-y-auto">
              <div className="text-slate-400 font-medium">Review Queue</div>
              {syncHealth.review_queue.map((r) => (
                <div
                  key={`${r.accountId}:${r.activityId}`}
                  className="p-2.5 rounded-lg bg-[#0C0F17] border border-amber-500/20 space-y-0.5"
                >
                  <div className="flex items-center justify-between gap-2 font-mono">
                    <span className="text-slate-100">
                      {r.activity.type} {r.activity.symbol || "—"} · {r.activity.date ?? "—"}
                    </span>
                    <span className="text-slate-400">
                      qty {r.activity.quantity ?? "—"} · amt {r.activity.amount ?? "—"}
                    </span>
                  </div>
                  <div className="text-amber-300/90">{r.reason}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </details>

      {/* Collapsible Sync Log (matches Cashflow) */}
      {syncHealth && syncHealth.recent_runs.length > 0 && (
        <details className="p-4 rounded-xl bg-[#121621] border border-[#1E2534] text-xs">
          <summary className="cursor-pointer font-semibold uppercase tracking-wider text-slate-400 select-none">
            Sync Log
          </summary>
          <div className="divide-y divide-[#1C2333] mt-3">
            {syncHealth.recent_runs.slice(0, 12).map((r) => (
              <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <div className="flex items-center gap-2">
                  {r.status === "success" ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                  ) : (
                    <ShieldAlert className="w-3.5 h-3.5 text-amber-400" />
                  )}
                  <span className="font-mono text-slate-200">{r.job}</span>
                  <span className="text-slate-500 font-mono">{r.trigger}</span>
                  <span className="text-slate-500 font-mono">{formatShortDateTime(r.started_at)}</span>
                </div>
                <div className="font-mono text-slate-400">
                  {r.summary}
                  {r.error && <span className="text-rose-400 ml-2">{r.error}</span>}
                </div>
              </div>
            ))}
          </div>
        </details>
      )}
    </div>
  );
}
