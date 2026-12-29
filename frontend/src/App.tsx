import { type MouseEvent, useCallback, useEffect, useState } from "react";
import {
  ArrowLeftRight,
  ExternalLink,
  Layers,
  LayoutDashboard,
  LogOut,
  RefreshCw,
  Settings2,
  TrendingUp,
} from "lucide-react";
import {
  ApiError,
  fetchAllocation,
  fetchAuthStatus,
  fetchHistory,
  fetchOverview,
  fetchSyncHealth,
  logoutSession,
} from "./api";
import { HoldingsView } from "./components/HoldingsView";
import { LoginGate } from "./components/LoginGate";
import { OverviewView } from "./components/OverviewView";
import { SyncSettingsView } from "./components/SyncSettingsView";
import { TradesView } from "./components/TradesView";
import {
  buildPath,
  type HoldingsFilters,
  navigateTo,
  parseLocation,
  type RouteState,
  type TabId,
  type TradesFilters,
} from "./router";
import type {
  AllocationGroupBy,
  AllocationResponse,
  Currency,
  HistoryResponse,
  PortfolioOverview,
  SyncHealth,
} from "./types";

export default function App() {
  const [route, setRoute] = useState<RouteState>(() => parseLocation());
  const [currency, setCurrency] = useState<Currency>(() => {
    const saved = localStorage.getItem("portfolio.currency");
    return saved === "JPY" ? "JPY" : "USD";
  });
  const [allocGroupBy, setAllocGroupBy] = useState<AllocationGroupBy>("symbol");
  const [refreshKey, setRefreshKey] = useState(0);

  const [authChecked, setAuthChecked] = useState(false);
  const [authEnabled, setAuthEnabled] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);

  const [overview, setOverview] = useState<PortfolioOverview | null>(null);
  const [allocation, setAllocation] = useState<AllocationResponse | null>(null);
  const [history, setHistory] = useState<HistoryResponse | null>(null);
  const [syncHealth, setSyncHealth] = useState<SyncHealth | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    const onPopState = () => setRoute(parseLocation());
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const go = useCallback(
    (
      nextTab: TabId,
      opts?: { holdings?: Partial<HoldingsFilters>; trades?: Partial<TradesFilters> },
      replace = false
    ) => {
      const nextHoldings: HoldingsFilters = {
        account: opts?.holdings?.account ?? "",
        assetClass: opts?.holdings?.assetClass ?? "",
        q: opts?.holdings?.q ?? "",
        includeExcluded: opts?.holdings?.includeExcluded ?? false,
      };
      const nextTrades: TradesFilters = {
        account: opts?.trades?.account ?? "",
        side: opts?.trades?.side ?? "",
        month: opts?.trades?.month ?? "",
        q: opts?.trades?.q ?? "",
      };
      const url = buildPath(nextTab, {
        holdings: nextTab === "holdings" ? nextHoldings : undefined,
        trades: nextTab === "trades" ? nextTrades : undefined,
      });
      navigateTo(url, replace);
      setRoute({ tab: nextTab, holdings: nextHoldings, trades: nextTrades });
    },
    []
  );

  const handleLinkClick = (nextTab: TabId) => (e: MouseEvent<HTMLAnchorElement>) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
    e.preventDefault();
    go(
      nextTab,
      {
        holdings: nextTab === "holdings" ? route.holdings : undefined,
        trades: nextTab === "trades" ? route.trades : undefined,
      },
      false
    );
  };

  useEffect(() => {
    fetchAuthStatus()
      .then((st) => {
        setAuthEnabled(st.auth_enabled);
        setAuthenticated(st.authenticated);
      })
      .catch(() => {
        setAuthEnabled(false);
        setAuthenticated(true);
      })
      .finally(() => setAuthChecked(true));
  }, []);

  const loadCore = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const [ov, alloc, hist, health] = await Promise.all([
        fetchOverview(currency),
        fetchAllocation(allocGroupBy, currency),
        fetchHistory(currency, "daily"),
        fetchSyncHealth(),
      ]);
      setOverview(ov);
      setAllocation(alloc);
      setHistory(hist);
      setSyncHealth(health);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setAuthEnabled(true);
        setAuthenticated(false);
        return;
      }
      setLoadError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [currency, allocGroupBy]);

  useEffect(() => {
    if (!authChecked || !authenticated) return;
    void loadCore();
  }, [authChecked, authenticated, loadCore, refreshKey]);

  async function handleLogout() {
    await logoutSession().catch(() => undefined);
    setAuthenticated(false);
  }

  function handleCurrency(c: Currency) {
    setCurrency(c);
    localStorage.setItem("portfolio.currency", c);
  }

  if (!authChecked) {
    return <div className="min-h-dvh bg-[#0B0D12]" />;
  }

  if (authEnabled && !authenticated) {
    return <LoginGate onUnlocked={() => setAuthenticated(true)} />;
  }

  const triggerReload = () => setRefreshKey((k) => k + 1);
  const failedSyncCount = syncHealth?.trade_sync_state.filter((s) => s.failed).length ?? 0;

  const navItems: Array<{
    id: TabId;
    href: string;
    label: string;
    icon: typeof LayoutDashboard;
    badge?: number;
  }> = [
    { id: "overview", href: "/", label: "Overview", icon: LayoutDashboard },
    { id: "holdings", href: "/holdings", label: "Holdings", icon: Layers },
    { id: "trades", href: "/trades", label: "Trades", icon: ArrowLeftRight },
    { id: "sync", href: "/sync", label: "Sync", icon: Settings2, badge: failedSyncCount },
  ];

  const stOk = Boolean(syncHealth?.snaptrade_configured);
  const fxOk = Boolean(syncHealth?.fx_latest_rate);

  return (
    <div className="min-h-dvh flex flex-col bg-[#0B0D12] text-[#F8FAFC] overflow-x-clip">
      {/* Top Bar */}
      <header className="sticky top-0 z-20 flex items-center justify-between gap-2 px-4 pt-safe pb-3 md:py-0 md:h-14 border-b border-[#1E2430] bg-[#0F1219]">
        <a href="/" onClick={handleLinkClick("overview")} className="flex items-center gap-2.5 min-w-0">
          <div className="w-7 h-7 rounded-lg flex items-center justify-center bg-emerald-500 text-[#04130D] shrink-0">
            <TrendingUp className="w-4 h-4 stroke-[2.5]" />
          </div>
          <span className="font-semibold text-sm tracking-tight text-slate-50">Portfolio</span>
        </a>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={triggerReload}
            title="Reload"
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-[#181E2A] transition"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin text-emerald-400" : ""}`} />
          </button>

          {authEnabled && (
            <button
              type="button"
              onClick={() => void handleLogout()}
              title="Lock"
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-[#181E2A] transition"
            >
              <LogOut className="w-4 h-4" />
            </button>
          )}

          <div className="inline-flex rounded-lg p-0.5 text-xs font-mono bg-[#181E2A] border border-[#263042]">
            <button
              type="button"
              onClick={() => handleCurrency("USD")}
              className={`px-2.5 py-1 rounded-md transition ${
                currency === "USD" ? "bg-emerald-500 text-[#04130D] font-semibold" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              USD
            </button>
            <button
              type="button"
              onClick={() => handleCurrency("JPY")}
              className={`px-2.5 py-1 rounded-md transition ${
                currency === "JPY" ? "bg-emerald-500 text-[#04130D] font-semibold" : "text-slate-400 hover:text-slate-200"
              }`}
            >
              JPY
            </button>
          </div>
        </div>
      </header>

      {/* Main Shell */}
      <div className="flex-1 flex min-h-0">
        {/* Desktop Left Rail */}
        <aside className="hidden md:flex md:sticky md:top-14 md:self-start md:h-[calc(100dvh-3.5rem)] md:overflow-y-auto w-52 shrink-0 border-r border-[#1E2430] bg-[#0D1017] p-3 flex-col justify-between">
          <nav className="space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = route.tab === item.id;
              return (
                <a
                  key={item.id}
                  href={item.href}
                  onClick={handleLinkClick(item.id)}
                  className={`w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg text-xs font-medium transition ${
                    active
                      ? "bg-[#182030] text-slate-50 border border-[#2A3548]"
                      : "text-slate-400 hover:text-slate-200 hover:bg-white/[0.02] border border-transparent"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className={`w-4 h-4 ${active ? "text-emerald-400" : "text-slate-500"}`} />
                    {item.label}
                  </span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="font-mono text-xs px-1.5 py-0.5 rounded-md bg-amber-500/20 text-amber-300 border border-amber-500/30">
                      {item.badge}
                    </span>
                  )}
                </a>
              );
            })}
          </nav>

          {/* Footer Status & Cross-App Link */}
          <div className="space-y-2">
            {overview?.cashflow_url && (
              <a
                href={overview.cashflow_url}
                target="_blank"
                rel="noreferrer"
                className="w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs text-slate-300 bg-[#121722] border border-[#1E2430] hover:border-emerald-500/40 transition"
              >
                <span>Cashflow</span>
                <ExternalLink className="w-3.5 h-3.5 text-slate-500" />
              </a>
            )}
            <div className="p-3 rounded-xl bg-[#121722] border border-[#1E2430] text-xs space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-slate-400">SnapTrade</span>
                <span className={stOk ? "text-emerald-400" : "text-amber-400"}>{stOk ? "●" : "○"}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-slate-400">FX USD/JPY</span>
                <span className={fxOk ? "text-emerald-400" : "text-amber-400"}>{fxOk ? "●" : "○"}</span>
              </div>
            </div>
          </div>
        </aside>

        {/* Active View */}
        <main className="flex-1 min-w-0 p-4 pb-24 md:pb-8 max-w-6xl mx-auto w-full">
          {loadError && (
            <div className="mb-4 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
              {loadError}
            </div>
          )}

          {currency === "JPY" && !overview?.latest_usd_jpy_rate && !loading && (
            <div className="mb-4 p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-300">
              USD/JPY FX rates are not synced yet. Open the Sync tab and click Sync next to FX Rates to display JPY values.
            </div>
          )}

          {route.tab === "overview" && (
            <OverviewView
              currency={currency}
              overview={overview}
              allocation={allocation}
              allocGroupBy={allocGroupBy}
              onChangeAllocGroupBy={setAllocGroupBy}
              history={history}
              onSelectAccount={(acctName) => go("holdings", { holdings: { account: acctName } })}
              onSelectSymbol={(sym) => go("holdings", { holdings: { q: sym } })}
              onGoHoldings={() => go("holdings")}
            />
          )}

          {route.tab === "holdings" && (
            <HoldingsView
              currency={currency}
              accounts={overview?.accounts ?? []}
              filters={route.holdings}
              onChangeFilters={(next) => go("holdings", { holdings: next }, true)}
              onDataChanged={triggerReload}
              refreshKey={refreshKey}
            />
          )}

          {route.tab === "trades" && (
            <TradesView
              currency={currency}
              filters={route.trades}
              onChangeFilters={(next) => go("trades", { trades: next }, true)}
              refreshKey={refreshKey}
            />
          )}

          {route.tab === "sync" && (
            <SyncSettingsView syncHealth={syncHealth} onDataChanged={triggerReload} />
          )}
        </main>
      </div>

      {/* Mobile PWA Bottom Tab Bar */}
      <nav className="md:hidden fixed bottom-0 inset-x-0 z-20 grid grid-cols-4 border-t border-[#1E2430] bg-[#0F1219]/95 backdrop-blur pb-safe">
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = route.tab === item.id;
          return (
            <a
              key={item.id}
              href={item.href}
              onClick={handleLinkClick(item.id)}
              className={`relative flex flex-col items-center gap-1 pt-2.5 pb-1 text-xs font-medium ${
                active ? "text-emerald-400" : "text-slate-500"
              }`}
            >
              <span className="relative">
                <Icon className="w-4 h-4" />
                {item.badge !== undefined && item.badge > 0 && (
                  <span className="absolute -top-1.5 -right-2.5 min-w-[16px] h-4 px-1 rounded bg-amber-500 text-[#0B0D12] font-mono font-bold text-[10px] leading-4 text-center">
                    {item.badge}
                  </span>
                )}
              </span>
              <span>{item.label}</span>
            </a>
          );
        })}
      </nav>
    </div>
  );
}
