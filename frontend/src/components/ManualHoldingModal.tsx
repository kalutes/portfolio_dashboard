import { type FormEvent, useEffect, useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import {
  createManualAccount,
  createManualHolding,
  deleteManualAccount,
  deleteManualHolding,
  fetchManualSnapshot,
  updateManualAccount,
  updateManualHolding,
} from "../api";
import type { ManualAccount, ManualHolding, ManualSnapshot } from "../types";

interface ManualHoldingModalProps {
  open: boolean;
  initialHoldingId?: string | null;
  onClose: () => void;
  onSaved: () => void;
}

export function ManualHoldingModal({ open, initialHoldingId, onClose, onSaved }: ManualHoldingModalProps) {
  const [snapshot, setSnapshot] = useState<ManualSnapshot>({ accounts: [], holdings: [] });
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Account editor state
  const [editingAcct, setEditingAcct] = useState<ManualAccount | null>(null);
  const [acctName, setAcctName] = useState("");
  const [acctInst, setAcctInst] = useState("");

  // Holding editor state
  const [holdingAcctId, setHoldingAcctId] = useState<string | null>(null);
  const [editingHolding, setEditingHolding] = useState<ManualHolding | null>(null);
  const [symbol, setSymbol] = useState("");
  const [description, setDescription] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [quoteSymbol, setQuoteSymbol] = useState("");
  const [manualValue, setManualValue] = useState("");
  const [manualAsOf, setManualAsOf] = useState("");
  const [costBasis, setCostBasis] = useState("");
  const [acquiredDate, setAcquiredDate] = useState("");
  const [cashEquivalent, setCashEquivalent] = useState(false);

  async function reload(focusHoldingId?: string | null) {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchManualSnapshot();
      setSnapshot(data);
      if (focusHoldingId) {
        const match = data.holdings.find((h) => h.id === focusHoldingId);
        if (match) startEditHolding(match);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (open) {
      setNotice(null);
      setError(null);
      if (!initialHoldingId) {
        setHoldingAcctId(null);
        setEditingHolding(null);
      }
      void reload(initialHoldingId);
    }
  }, [open, initialHoldingId]);

  if (!open) return null;

  function startNewHolding(accountId: string) {
    setHoldingAcctId(accountId);
    setEditingHolding(null);
    setSymbol("");
    setDescription("");
    setQuantity("1");
    setQuoteSymbol("");
    setManualValue("");
    setManualAsOf("");
    setCostBasis("");
    setAcquiredDate("");
    setCashEquivalent(false);
  }

  function startEditHolding(h: ManualHolding) {
    setHoldingAcctId(h.accountId);
    setEditingHolding(h);
    setSymbol(h.symbol);
    setDescription(h.description);
    setQuantity(String(h.quantity));
    setQuoteSymbol(h.quoteSymbol);
    setManualValue(h.manualValue !== null ? String(h.manualValue) : "");
    setManualAsOf(h.manualAsOf ?? "");
    setCostBasis(h.costBasis !== null ? String(h.costBasis) : "");
    setAcquiredDate(h.acquiredDate ?? "");
    setCashEquivalent(h.cashEquivalent);
  }

  async function handleSaveAccount(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (editingAcct) {
        await updateManualAccount(editingAcct.id, acctName, acctInst);
        setNotice("Account updated.");
      } else {
        await createManualAccount(acctName, acctInst);
        setNotice("Account added.");
      }
      setEditingAcct(null);
      setAcctName("");
      setAcctInst("");
      await reload();
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteAccount(id: string) {
    if (!window.confirm("Delete this manual account and all its holdings?")) return;
    setBusy(true);
    setError(null);
    try {
      await deleteManualAccount(id);
      setNotice("Account deleted.");
      await reload();
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveHolding(e: FormEvent) {
    e.preventDefault();
    if (!holdingAcctId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const payload = {
        account_id: holdingAcctId,
        symbol,
        description,
        quantity: Number(quantity),
        cash_equivalent: cashEquivalent,
        quote_symbol: quoteSymbol,
        manual_value: manualValue.trim() ? Number(manualValue) : null,
        manual_as_of: manualAsOf.trim() || null,
        cost_basis: costBasis.trim() ? Number(costBasis) : null,
        acquired_date: acquiredDate.trim() || null,
      };
      if (editingHolding) {
        await updateManualHolding(editingHolding.id, payload);
        setNotice("Holding updated.");
      } else {
        await createManualHolding(payload);
        setNotice("Holding added.");
      }
      setHoldingAcctId(null);
      setEditingHolding(null);
      await reload();
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteHolding(id: string) {
    if (!window.confirm("Delete this manual holding?")) return;
    setBusy(true);
    setError(null);
    try {
      await deleteManualHolding(id);
      setNotice("Holding deleted.");
      await reload();
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-xs p-3">
      <div className="w-full max-w-2xl max-h-[88dvh] flex flex-col rounded-2xl bg-[#121621] border border-[#263042] shadow-2xl overflow-hidden">
        <div className="flex items-center justify-between px-4 py-3 border-b border-[#1E2534] bg-[#0F1219]">
          <h3 className="text-sm font-semibold text-slate-100">Manual Holdings</h3>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-[#181E2A]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 overflow-y-auto space-y-4 text-xs">
          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300">{error}</div>
          )}
          {notice && (
            <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300">
              {notice}
            </div>
          )}

          {/* Add / Edit Account Form */}
          <form onSubmit={handleSaveAccount} className="p-3 rounded-xl bg-[#0C0F17] border border-[#1C2333] space-y-2.5">
            <div className="font-semibold text-slate-300">
              {editingAcct ? `Edit Account: ${editingAcct.name}` : "Add Manual Account"}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <input
                required
                value={acctName}
                onChange={(e) => setAcctName(e.target.value)}
                placeholder="Account name"
                className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
              />
              <input
                required
                value={acctInst}
                onChange={(e) => setAcctInst(e.target.value)}
                placeholder="Institution"
                className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
              />
            </div>
            <div className="flex items-center gap-2">
              <button
                type="submit"
                disabled={busy}
                className="px-3 py-1.5 rounded-lg font-semibold bg-emerald-500 text-[#04130D] hover:bg-emerald-400 disabled:opacity-50"
              >
                {editingAcct ? "Save Account" : "Add Account"}
              </button>
              {editingAcct && (
                <button
                  type="button"
                  onClick={() => {
                    setEditingAcct(null);
                    setAcctName("");
                    setAcctInst("");
                  }}
                  className="px-3 py-1.5 rounded-lg bg-[#181E2A] text-slate-300 border border-[#263042]"
                >
                  Cancel
                </button>
              )}
            </div>
          </form>

          {/* Holding Editor Form when active */}
          {holdingAcctId && (
            <form onSubmit={handleSaveHolding} className="p-3 rounded-xl bg-[#0C0F17] border border-emerald-500/30 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-emerald-300">
                  {editingHolding ? `Edit Holding: ${editingHolding.symbol}` : "Add Holding"}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setHoldingAcctId(null);
                    setEditingHolding(null);
                  }}
                  className="text-slate-400 hover:text-slate-200"
                >
                  Cancel
                </button>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input
                  required
                  value={symbol}
                  onChange={(e) => setSymbol(e.target.value)}
                  placeholder="Symbol (e.g. VTI)"
                  className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
                />
                <input
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Description (optional)"
                  className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
                />
                <input
                  required
                  type="number"
                  step="any"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  placeholder="Quantity"
                  className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
                />
                <input
                  value={quoteSymbol}
                  onChange={(e) => setQuoteSymbol(e.target.value)}
                  placeholder="Yahoo quote symbol (optional)"
                  className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
                />
                <input
                  type="number"
                  step="any"
                  value={manualValue}
                  onChange={(e) => setManualValue(e.target.value)}
                  placeholder="Manual total value USD (optional)"
                  className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
                />
                <input
                  type="date"
                  value={manualAsOf}
                  onChange={(e) => setManualAsOf(e.target.value)}
                  title="Manual valuation date"
                  className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
                />
                <input
                  type="number"
                  step="any"
                  min="0"
                  value={costBasis}
                  onChange={(e) => setCostBasis(e.target.value)}
                  placeholder="Total cost basis USD (optional)"
                  className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
                />
                <input
                  type="date"
                  value={acquiredDate}
                  onChange={(e) => setAcquiredDate(e.target.value)}
                  title="Acquisition date"
                  className="px-2.5 py-1.5 rounded-lg bg-[#121621] border border-[#263042] text-slate-100 outline-none focus:border-emerald-500/70"
                />
              </div>
              <label className="inline-flex items-center gap-2 text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={cashEquivalent}
                  onChange={(e) => setCashEquivalent(e.target.checked)}
                  className="accent-emerald-500"
                />
                Cash or cash-equivalent holding
              </label>
              <div>
                <button
                  type="submit"
                  disabled={busy}
                  className="px-3.5 py-1.5 rounded-lg font-semibold bg-emerald-500 text-[#04130D] hover:bg-emerald-400 disabled:opacity-50"
                >
                  {editingHolding ? "Save Holding" : "Add Holding"}
                </button>
              </div>
            </form>
          )}

          {/* Existing Manual Accounts & Holdings */}
          {loading ? (
            <div className="py-6 text-center text-slate-500">Loading...</div>
          ) : snapshot.accounts.length === 0 ? (
            <div className="py-4 text-center text-slate-500">No manual accounts yet.</div>
          ) : (
            <div className="space-y-3">
              {snapshot.accounts.map((a) => {
                const acctHoldings = snapshot.holdings.filter((h) => h.accountId === a.id);
                return (
                  <div key={a.id} className="p-3 rounded-xl bg-[#0C0F17] border border-[#1C2333] space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <span className="font-semibold text-slate-100">{a.name}</span>
                        <span className="text-slate-500 ml-2">{a.institution}</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => startNewHolding(a.id)}
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 hover:bg-emerald-500/25"
                        >
                          <Plus className="w-3 h-3" /> Holding
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingAcct(a);
                            setAcctName(a.name);
                            setAcctInst(a.institution);
                          }}
                          className="px-2 py-1 rounded-md bg-[#181E2A] text-slate-300 border border-[#263042]"
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDeleteAccount(a.id)}
                          className="p-1 rounded-md text-slate-500 hover:text-rose-400"
                          title="Delete account"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>

                    {acctHoldings.length === 0 ? (
                      <div className="text-slate-500 py-1">No holdings in this account.</div>
                    ) : (
                      <div className="divide-y divide-[#181E2A]">
                        {acctHoldings.map((h) => (
                          <div key={h.id} className="flex items-center justify-between gap-2 py-1.5">
                            <div className="min-w-0">
                              <span className="font-mono font-semibold text-slate-100">{h.symbol}</span>
                              <span className="text-slate-400 ml-2 font-mono">{h.quantity} units</span>
                              {h.quoteSymbol && (
                                <span className="ml-2 text-[11px] text-sky-300 font-mono">Yahoo:{h.quoteSymbol}</span>
                              )}
                              {h.manualValue !== null && (
                                <span className="ml-2 text-[11px] text-slate-400 font-mono">
                                  Manual ${h.manualValue.toLocaleString()}
                                </span>
                              )}
                            </div>
                            <div className="flex items-center gap-1.5 shrink-0">
                              <button
                                type="button"
                                onClick={() => startEditHolding(h)}
                                className="px-2 py-0.5 rounded bg-[#181E2A] text-slate-300 border border-[#263042]"
                              >
                                Edit
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleDeleteHolding(h.id)}
                                className="p-1 text-slate-500 hover:text-rose-400"
                                title="Delete holding"
                              >
                                <Trash2 className="w-3 h-3" />
                              </button>
                            </div>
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
      </div>
    </div>
  );
}
