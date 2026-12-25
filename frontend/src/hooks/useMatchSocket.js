import { useEffect, useRef, useState } from "react";
import { apiRequest, WS_BASE } from "../api";

function saveScoreboardCache(matchId, sb) {
  try {
    localStorage.setItem(`krikbuzz_sb_${matchId}`, JSON.stringify(sb));
  } catch {}
}
function loadScoreboardCache(matchId) {
  try {
    const raw = localStorage.getItem(`krikbuzz_sb_${matchId}`);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function useMatchSocket(matchId, { onChat, onLeaderboard, onSummary } = {}) {
  const [scoreboard, setScoreboard] = useState(null);
  const [balls, setBalls] = useState([]);
  const [connStatus, setConnStatus] = useState("connecting"); // connecting | live | reconnecting | offline
  const [error, setError] = useState(null);

  const lastSeqRef = useRef(0);
  const callbacksRef = useRef({ onChat, onLeaderboard, onSummary });

  useEffect(() => {
    callbacksRef.current = { onChat, onLeaderboard, onSummary };
  });

  useEffect(() => {
    if (!matchId) return;

    let cancelled = false;
    let ws = null;
    let retryTimer = null;
    let attempts = 0;

    // Reset state cleanly when switching matches (just like Round 1 Q1!)
    setScoreboard(null);
    const cachedSb = loadScoreboardCache(matchId);
    if (cachedSb) setScoreboard(cachedSb);
    setBalls([]);
    setError(null);
    setConnStatus("connecting");
    lastSeqRef.current = 0;

    // Initial snapshot so the scoreboard shows immediately even before the first WS message
    apiRequest(`/api/matches/${encodeURIComponent(matchId)}`)
      .then((data) => {
        if (!cancelled && data?.scoreboard) {
          setScoreboard(data.scoreboard);
          saveScoreboardCache(matchId, data.scoreboard);
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err.message);
      });

    function connect() {
      if (cancelled) return;
      const since = lastSeqRef.current;
      const url = `${WS_BASE}/ws?matchId=${encodeURIComponent(matchId)}&since=${since}`;
      ws = new WebSocket(url);

      ws.onopen = () => {
        if (cancelled) return;
        attempts = 0;
        setConnStatus("live");
        setError(null);
      };

      ws.onmessage = (event) => {
        if (cancelled) return;
        let msg;
        try {
          msg = JSON.parse(event.data);
        } catch {
          return;
        }

        if (msg.type === "ball") {
          if (typeof msg.seq === "number" && msg.seq > lastSeqRef.current) {
            lastSeqRef.current = msg.seq;
          }
          if (msg.scoreboard) {
            setScoreboard(msg.scoreboard);
            saveScoreboardCache(matchId, msg.scoreboard);
          }

          setBalls((prev) => {
            // Deduplicate on replay/reconnect
            if (prev.some((b) => b.seq === msg.seq)) return prev;

            // Detect demo match looping from innings 2 back to innings 1
            const latest = prev[prev.length - 1];
            if (latest && latest.innings === 2 && msg.innings === 1) {
              return [msg];
            }
            return [...prev, msg];
          });
        } else if (msg.type === "commentary") {
          // Patch commentary onto its matching ball without reordering anything
          setBalls((prev) =>
            prev.map((b) =>
              b.seq === msg.seq
                ? { ...b, commentary: msg.commentary || msg.text }
                : b
            )
          );
        } else if (msg.type === "chat") {
          callbacksRef.current.onChat?.(msg);
        } else if (msg.type === "leaderboard_update") {
          callbacksRef.current.onLeaderboard?.(msg);
        } else if (msg.type === "innings_summary") {
          callbacksRef.current.onSummary?.(msg);
        }
      };

      ws.onclose = () => {
        if (cancelled) return;
        attempts += 1;
        setConnStatus("reconnecting");
        // Exponential backoff capped at 5 seconds
        const delayMs = Math.min(1000 * 2 ** (attempts - 1), 5000);
        retryTimer = setTimeout(connect, delayMs);
      };

      ws.onerror = () => {
        // onclose always fires after onerror and handles reconnection
        ws.close();
      };
    }

    connect();

    // Cleanup runs when matchId changes or component unmounts (prevents duplicate sockets in React StrictMode)
    return () => {
      cancelled = true;
      if (retryTimer) clearTimeout(retryTimer);
      if (ws) ws.close();
    };
  }, [matchId]);

  return { scoreboard, balls, connStatus, error };
}

