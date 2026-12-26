import { useCallback, useEffect, useRef, useState } from "react";
import { apiRequest } from "./api";
import { useMatchSocket } from "./hooks/useMatchSocket";
import AuthModal from "./components/AuthModal";
import Scoreboard from "./components/Scoreboard";
import CreaseStrip from "./components/CreaseStrip";
import BallFeed from "./components/BallFeed";
import Scorecard from "./components/Scorecard";
import PredictionPanel from "./components/PredictionPanel";
import Leaderboard from "./components/Leaderboard";
import FanChat from "./components/FanChat";
import AskMatch from "./components/AskMatch";

const TOKEN_KEY = "krikbuzz_token";

function readStoredToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

function saveStoredToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // Ignore storage errors in restricted browsing modes
  }
}

const MOBILE_TABS = [
  { id: "feed", label: "Feed" },
  { id: "scorecard", label: "Scorecard" },
  { id: "predict", label: "Predict" },
  { id: "leaderboard", label: "Ranks" },
  { id: "chat", label: "Chat" },
  { id: "ask", label: "Ask AI" },
];

const DESKTOP_LEFT_TABS = [
  { id: "feed", label: "Live Feed" },
  { id: "scorecard", label: "Scorecard" },
];

const DESKTOP_TABS = MOBILE_TABS.filter(
  (t) => t.id !== "feed" && t.id !== "scorecard"
);

export default function App() {
  const matchId = "demo";

  const [token, setToken] = useState(readStoredToken);
  const [user, setUser] = useState(null);
  const [authModal, setAuthModal] = useState({ open: false, mode: "login" });

  const [installPrompt, setInstallPrompt] = useState(null);
  const [isStandalone, setIsStandalone] = useState(() =>
    typeof window !== "undefined"
      ? window.matchMedia("(display-mode: standalone)").matches
      : false
  );

  const [isDesktop, setIsDesktop] = useState(() =>
    typeof window !== "undefined" ? window.matchMedia("(min-width: 960px)").matches : false
  );
  const [activeTab, setActiveTab] = useState("feed");
  const [leftTab, setLeftTab] = useState("feed");
  const [pinnedInnings, setPinnedInnings] = useState(null);

  const [chatMessages, setChatMessages] = useState([]);
  const [chatLoading, setChatLoading] = useState(true);
  const [chatError, setChatError] = useState("");

  const [leaderboard, setLeaderboard] = useState([]);
  const [lbLoading, setLbLoading] = useState(true);
  const [lastScoredEvent, setLastScoredEvent] = useState(null);

  const [predictions, setPredictions] = useState([]);
  const [summaries, setSummaries] = useState([]);
  const [adminBusy, setAdminBusy] = useState(false);

  const tabRefs = useRef({});
  const leftTabRefs = useRef({});
  const prevInningsRef = useRef(null);

  const tabs = isDesktop ? DESKTOP_TABS : MOBILE_TABS;

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 960px)");
    const onChange = (e) => setIsDesktop(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    const onBeforeInstall = (e) => {
      e.preventDefault();
      setInstallPrompt(e);
    };
    const onInstalled = () => {
      setInstallPrompt(null);
      setIsStandalone(true);
    };
    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onBeforeInstall);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  useEffect(() => {
    if (isDesktop && (activeTab === "feed" || activeTab === "scorecard")) {
      setLeftTab(activeTab);
      setActiveTab("predict");
    }
  }, [isDesktop, activeTab]);

  useEffect(() => {
    if (!token) {
      setUser(null);
      return;
    }
    let cancelled = false;
    apiRequest("/api/auth/me", { token })
      .then((data) => {
        if (!cancelled) setUser(data.user);
      })
      .catch(() => {
        if (!cancelled) {
          saveStoredToken("");
          setToken("");
          setUser(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const refreshLeaderboard = useCallback(() => {
    apiRequest(`/api/matches/${encodeURIComponent(matchId)}/leaderboard`)
      .then((data) => setLeaderboard(data.leaderboard || []))
      .catch(() => {})
      .finally(() => setLbLoading(false));
  }, [matchId]);

  const refreshMyPredictions = useCallback(() => {
    if (!token) {
      setPredictions([]);
      return;
    }
    apiRequest(`/api/matches/${encodeURIComponent(matchId)}/predictions/me`, { token })
      .then((data) => setPredictions(data.predictions || []))
      .catch(() => {});
  }, [matchId, token]);

  useEffect(() => {
    setChatLoading(true);
    setChatError("");
    apiRequest(`/api/matches/${encodeURIComponent(matchId)}/chat?limit=50`)
      .then((data) => setChatMessages(data.messages || []))
      .catch((err) => setChatError(err.message))
      .finally(() => setChatLoading(false));

    setLbLoading(true);
    refreshLeaderboard();

    apiRequest(`/api/matches/${encodeURIComponent(matchId)}/summaries`)
      .then((data) => setSummaries(data.summaries || []))
      .catch(() => {});
  }, [matchId, refreshLeaderboard]);

  useEffect(() => {
    refreshMyPredictions();
  }, [refreshMyPredictions]);

  const handleChatEvent = useCallback((msg) => {
    setChatMessages((prev) => {
      if (prev.some((m) => m.id === msg.id)) return prev;
      return [...prev, msg].slice(-100);
    });
  }, []);

  const handleLeaderboardEvent = useCallback(
    (msg) => {
      if (Array.isArray(msg.leaderboard)) {
        setLeaderboard(msg.leaderboard);
      }
      setLastScoredEvent({
        innings: msg.innings,
        over: msg.over,
        actual_runs: msg.actual_runs,
      });
      refreshMyPredictions();
    },
    [refreshMyPredictions]
  );

  const handleSummaryEvent = useCallback((msg) => {
    setSummaries((prev) => {
      if (prev.some((s) => s.innings === msg.innings)) return prev;
      return [...prev, { innings: msg.innings, highlights: msg.highlights }].sort(
        (a, b) => a.innings - b.innings
      );
    });
  }, []);

  const handleCloseAuth = useCallback(() => {
    setAuthModal((prev) => ({ ...prev, open: false }));
  }, []);

  const handleNeedAuth = useCallback((mode = "login") => {
    setAuthModal({ open: true, mode });
  }, []);

  const handleAuthSuccess = useCallback((newToken, newUser) => {
    saveStoredToken(newToken);
    setToken(newToken);
    setUser(newUser);
  }, []);

  const handleInstallApp = useCallback(async () => {
    if (!installPrompt) return;
    try {
      await installPrompt.prompt();
      await installPrompt.userChoice;
    } catch {
      // Ignore dismissed or browser-blocked prompt errors
    } finally {
      setInstallPrompt(null);
    }
  }, [installPrompt]);

  const { scoreboard, balls, connStatus, error: wsError } = useMatchSocket(matchId, {
    onChat: handleChatEvent,
    onLeaderboard: handleLeaderboardEvent,
    onSummary: handleSummaryEvent,
  });

  // Auto-follow live innings transition & reset per-match data on demo loop
  useEffect(() => {
    if (!scoreboard) return;
    if (prevInningsRef.current === 2 && scoreboard.innings === 1) {
      setSummaries([]);
      setLastScoredEvent(null);
      setPinnedInnings(null);
      refreshMyPredictions();
      refreshLeaderboard();
    } else if (prevInningsRef.current === 1 && scoreboard.innings === 2) {
      setPinnedInnings(null);
    }
    prevInningsRef.current = scoreboard.innings;
  }, [scoreboard, refreshMyPredictions, refreshLeaderboard]);

  const selectedInnings = pinnedInnings ?? (scoreboard?.innings || 1);

  function handleLogout() {
    saveStoredToken("");
    setToken("");
    setUser(null);
    setPredictions([]);
  }

  async function handleAdminSimulate(override) {
    if (!token || user?.role !== "admin") return;
    setAdminBusy(true);
    try {
      await apiRequest(`/api/matches/${encodeURIComponent(matchId)}/simulate`, {
        method: "POST",
        token,
        body: override || undefined,
      });
    } catch (err) {
      setChatError(err.message);
    } finally {
      setAdminBusy(false);
    }
  }

  function handleRovingKeyDown(e, currentIndex, list, setSelected, refs) {
    let nextIndex = null;
    if (e.key === "ArrowRight") nextIndex = (currentIndex + 1) % list.length;
    else if (e.key === "ArrowLeft") nextIndex = (currentIndex - 1 + list.length) % list.length;
    else if (e.key === "Home") nextIndex = 0;
    else if (e.key === "End") nextIndex = list.length - 1;

    if (nextIndex !== null) {
      e.preventDefault();
      const targetTab = list[nextIndex];
      setSelected(targetTab.id);
      refs.current[targetTab.id]?.focus();
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <h1 className="brand">
          Krikbuzz <span>Live</span>
        </h1>

        <div className="topbar-right">
          <div className={`status-pill ${connStatus}`} role="status" aria-live="polite">
            <span className="status-dot" aria-hidden="true" />
            {connStatus}
          </div>

          {installPrompt && !isStandalone && (
            <button
              type="button"
              className="btn-ghost-sm"
              onClick={handleInstallApp}
            >
              Install app
            </button>
          )}

          {user ? (
            <>
              <span className="user-pill">
                {user.name}
                {user.role === "admin" && <span className="role-badge">Admin</span>}
              </span>
              <button type="button" className="btn-ghost-sm" onClick={handleLogout}>
                Log out
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                className="btn-ghost-sm"
                onClick={() => handleNeedAuth("login")}
              >
                Log in
              </button>
              <button
                type="button"
                className="btn-primary-sm"
                onClick={() => handleNeedAuth("signup")}
              >
                Sign up
              </button>
            </>
          )}
        </div>
      </header>

      {wsError && (
        <div className="error-banner mb-sm" role="alert">
          {wsError}
        </div>
      )}

      <Scoreboard
        scoreboard={scoreboard}
        summaries={summaries}
        isAdmin={user?.role === "admin"}
        adminBusy={adminBusy}
        onAdminSimulate={handleAdminSimulate}
      />

      <CreaseStrip scoreboard={scoreboard} />

      <main className="main-grid">
        {isDesktop && (
          <section className="left-column" aria-label="Live feed and scorecard">
            <div className="tablist" role="tablist" aria-label="Feed and scorecard">
              {DESKTOP_LEFT_TABS.map((tab, idx) => {
                const selected = leftTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    ref={(el) => {
                      leftTabRefs.current[tab.id] = el;
                    }}
                    type="button"
                    role="tab"
                    id={`left-tab-${tab.id}`}
                    aria-selected={selected}
                    aria-controls={`left-panel-${tab.id}`}
                    tabIndex={selected ? 0 : -1}
                    className="tab-btn"
                    onClick={() => setLeftTab(tab.id)}
                    onKeyDown={(e) =>
                      handleRovingKeyDown(
                        e,
                        idx,
                        DESKTOP_LEFT_TABS,
                        setLeftTab,
                        leftTabRefs
                      )
                    }
                  >
                    {tab.label}
                  </button>
                );
              })}
            </div>

            <div
              role="tabpanel"
              id="left-panel-feed"
              aria-labelledby="left-tab-feed"
              hidden={leftTab !== "feed"}
            >
              <BallFeed balls={balls} loading={!scoreboard} />
            </div>

            <div
              role="tabpanel"
              id="left-panel-scorecard"
              aria-labelledby="left-tab-scorecard"
              hidden={leftTab !== "scorecard"}
            >
              <Scorecard
                scoreboard={scoreboard}
                selectedInnings={selectedInnings}
                onSelectInnings={setPinnedInnings}
              />
            </div>
          </section>
        )}

        <div className="right-column">
          <div className="tablist" role="tablist" aria-label="Match centre sections">
            {tabs.map((tab, idx) => {
              const selected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  ref={(el) => {
                    tabRefs.current[tab.id] = el;
                  }}
                  type="button"
                  role="tab"
                  id={`tab-${tab.id}`}
                  aria-selected={selected}
                  aria-controls={`panel-${tab.id}`}
                  tabIndex={selected ? 0 : -1}
                  className="tab-btn"
                  onClick={() => setActiveTab(tab.id)}
                  onKeyDown={(e) =>
                    handleRovingKeyDown(e, idx, tabs, setActiveTab, tabRefs)
                  }
                >
                  {tab.label}
                </button>
              );
            })}
          </div>

          {!isDesktop && (
            <>
              <div
                role="tabpanel"
                id="panel-feed"
                aria-labelledby="tab-feed"
                hidden={activeTab !== "feed"}
              >
                <BallFeed balls={balls} loading={!scoreboard} />
              </div>

              <div
                role="tabpanel"
                id="panel-scorecard"
                aria-labelledby="tab-scorecard"
                hidden={activeTab !== "scorecard"}
              >
                <Scorecard
                  scoreboard={scoreboard}
                  selectedInnings={selectedInnings}
                  onSelectInnings={setPinnedInnings}
                />
              </div>
            </>
          )}

          <div
            role="tabpanel"
            id="panel-predict"
            aria-labelledby="tab-predict"
            hidden={activeTab !== "predict"}
          >
            <PredictionPanel
              matchId={matchId}
              scoreboard={scoreboard}
              user={user}
              token={token}
              predictions={predictions}
              onPredicted={(newPred) => {
                setPredictions((prev) => [...prev, newPred]);
                refreshLeaderboard();
              }}
              onNeedAuth={handleNeedAuth}
            />
          </div>

          <div
            role="tabpanel"
            id="panel-leaderboard"
            aria-labelledby="tab-leaderboard"
            hidden={activeTab !== "leaderboard"}
          >
            <Leaderboard
              rows={leaderboard}
              currentUserId={user?.id}
              loading={lbLoading}
              lastScoredEvent={lastScoredEvent}
            />
          </div>

          <div
            role="tabpanel"
            id="panel-chat"
            aria-labelledby="tab-chat"
            hidden={activeTab !== "chat"}
          >
            <FanChat
              matchId={matchId}
              messages={chatMessages}
              user={user}
              token={token}
              loading={chatLoading}
              error={chatError}
              onMessageSent={handleChatEvent}
              onNeedAuth={handleNeedAuth}
            />
          </div>

          <div
            role="tabpanel"
            id="panel-ask"
            aria-labelledby="tab-ask"
            hidden={activeTab !== "ask"}
          >
            <AskMatch matchId={matchId} />
          </div>
        </div>
      </main>

      <AuthModal
        open={authModal.open}
        initialMode={authModal.mode}
        onClose={handleCloseAuth}
        onSuccess={handleAuthSuccess}
      />
    </div>
  );
}