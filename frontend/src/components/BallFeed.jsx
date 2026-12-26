import { useMemo, useState } from "react";
import { ballBadge } from "../utils/format";

export default function BallFeed({ balls, loading }) {
  // "live" follows the current innings automatically; "all" shows both innings together
  const [selectedInnings, setSelectedInnings] = useState("live");
  const [sortOrder, setSortOrder] = useState("newest"); // "newest" | "oldest"

  const availableInnings = useMemo(() => {
    const set = new Set();
    for (const b of balls) {
      if (b.innings != null) set.add(b.innings);
    }
    return [...set].sort((a, b) => a - b);
  }, [balls]);

  const effectiveInnings = useMemo(() => {
    if (availableInnings.length === 0) return "all";
    if (selectedInnings === "all") return "all";
    if (selectedInnings === "live" || !availableInnings.includes(selectedInnings)) {
      return availableInnings[availableInnings.length - 1];
    }
    return selectedInnings;
  }, [availableInnings, selectedInnings]);

  // Track the 2 newest balls by seq so "Generating commentary…" stays accurate in either sort order
  const latestSeqs = useMemo(() => {
    const recent = [...balls].sort((a, b) => b.seq - a.seq).slice(0, 2);
    return new Set(recent.map((b) => b.seq));
  }, [balls]);

  const displayedBalls = useMemo(() => {
    const filtered =
      effectiveInnings === "all"
        ? balls
        : balls.filter((b) => b.innings === effectiveInnings);

    return [...filtered].sort((a, b) =>
      sortOrder === "oldest" ? a.seq - b.seq : b.seq - a.seq
    );
  }, [balls, effectiveInnings, sortOrder]);

  const showInningsTabs = availableInnings.length > 1;
  const countLabel =
    effectiveInnings === "all"
      ? `${displayedBalls.length} balls loaded`
      : `${displayedBalls.length} balls · Inns ${effectiveInnings}`;

  return (
    <div className="card panel-card">
      <div className="panel-head">
        <h2 className="section-title">Ball-by-ball feed</h2>
        <span className="muted-xs">{countLabel}</span>
      </div>

      {balls.length > 0 && (
        <div
          className="feed-controls"
          role="toolbar"
          aria-label="Ball feed filters"
        >
          {showInningsTabs && (
            <div className="feed-innings-group" role="group" aria-label="Select innings">
              {availableInnings.map((inn) => {
                const active = effectiveInnings === inn;
                return (
                  <button
                    key={inn}
                    type="button"
                    className={`feed-pill ${active ? "active" : ""}`}
                    aria-pressed={active}
                    onClick={() =>
                      setSelectedInnings(
                        inn === availableInnings[availableInnings.length - 1]
                          ? "live"
                          : inn
                      )
                    }
                  >
                    {inn === 1 ? "1st Inns" : inn === 2 ? "2nd Inns" : `Inns ${inn}`}
                  </button>
                );
              })}
              <button
                type="button"
                className={`feed-pill ${effectiveInnings === "all" ? "active" : ""}`}
                aria-pressed={effectiveInnings === "all"}
                onClick={() => setSelectedInnings("all")}
              >
                All
              </button>
            </div>
          )}

          <button
            type="button"
            className="feed-pill feed-sort-btn"
            onClick={() =>
              setSortOrder((prev) => (prev === "newest" ? "oldest" : "newest"))
            }
          >
            {sortOrder === "newest" ? "Newest first ↓" : "Ball 0.1 first ↑"}
          </button>
        </div>
      )}

      {loading && displayedBalls.length === 0 ? (
        <p className="empty-state">Loading deliveries…</p>
      ) : displayedBalls.length === 0 ? (
        <p className="empty-state">Waiting for the next delivery…</p>
      ) : (
        <ul
          className="feed-list"
          aria-label={
            effectiveInnings === "all"
              ? "All deliveries"
              : `Innings ${effectiveInnings} deliveries`
          }
        >
          {displayedBalls.map((b) => {
            const badge = ballBadge(b);
            return (
              <li key={b.seq} className="feed-item">
                <div className="feed-meta">
                  {showInningsTabs && effectiveInnings === "all" && (
                    <span className="feed-inn-tag">I{b.innings}</span>
                  )}
                  {b.ball_label}
                </div>
                <span
                  className={`ball-chip ${badge.cls}`}
                  aria-label={`Outcome ${badge.text}`}
                >
                  {badge.text}
                </span>
                <div className="feed-body">
                  <p className="feed-headline">
                    {b.bowler} to {b.batter}
                  </p>
                  <p className="feed-commentary">
                    {b.commentary ||
                      (latestSeqs.has(b.seq)
                        ? "Generating commentary…"
                        : `${b.is_wicket ? "WICKET!" : `${b.total_runs} run${b.total_runs === 1 ? "" : "s"}`} — ${b.bowler} to ${b.batter}.`)}
                  </p>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}