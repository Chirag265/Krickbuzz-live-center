import { ballBadge } from "../utils/format";

export default function BallFeed({ balls, loading }) {
  const recentBalls = [...balls].reverse().slice(0, 30);

  return (
    <div className="card panel-card">
      <div className="panel-head">
        <h2 className="section-title">Ball-by-ball feed</h2>
        <span className="muted-xs">{balls.length} balls loaded</span>
      </div>

      {loading && recentBalls.length === 0 ? (
        <p className="empty-state">Loading deliveries…</p>
      ) : recentBalls.length === 0 ? (
        <p className="empty-state">Waiting for the next delivery…</p>
      ) : (
        <ul className="feed-list" aria-label="Recent deliveries">
          {recentBalls.map((b, idx) => {
            const badge = ballBadge(b);
            return (
              <li key={b.seq} className="feed-item">
                <div className="feed-meta">{b.ball_label}</div>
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
                      (idx < 2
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