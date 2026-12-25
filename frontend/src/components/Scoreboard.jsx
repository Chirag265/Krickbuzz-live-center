import { ballBadge } from "../utils/format";

export default function Scoreboard({
  scoreboard,
  summaries,
  isAdmin,
  adminBusy,
  onAdminSimulate,
}) {
  if (!scoreboard) {
    return (
      <section className="card" aria-label="Live scoreboard">
        <p className="empty-state">Loading live scoreboard…</p>
      </section>
    );
  }

  return (
    <section className="card scoreboard-card" aria-label="Live scoreboard">
      <div className="score-top-meta">
        <span className="score-team">
          {scoreboard.batting_team} batting vs {scoreboard.bowling_team} · Innings{" "}
          {scoreboard.innings} of 2
        </span>
        <span className={`match-badge ${scoreboard.status}`}>
          {scoreboard.status === "completed" ? "Final" : `Seq #${scoreboard.current_seq}`}
        </span>
      </div>

      <div className="score-row">
        <div className="score-main" aria-live="polite">
          {scoreboard.runs}/{scoreboard.wickets}
          <span className="score-overs"> ({scoreboard.overs})</span>
        </div>
        <div className="score-meta">
          <span>
            CRR <strong>{scoreboard.run_rate}</strong>
          </span>
          {scoreboard.extras > 0 && (
            <span>
              Extras <strong>{scoreboard.extras}</strong>
            </span>
          )}
          {scoreboard.target != null && (
            <span>
              Target <strong>{scoreboard.target}</strong>
            </span>
          )}
        </div>
      </div>

      {scoreboard.innings === 2 &&
        scoreboard.required_runs != null &&
        !scoreboard.result && (
          <p className="chase-line">
            {scoreboard.batting_team} need <strong>{scoreboard.required_runs}</strong>{" "}
            {scoreboard.required_runs === 1 ? "run" : "runs"} in{" "}
            <strong>{scoreboard.balls_remaining}</strong>{" "}
            {scoreboard.balls_remaining === 1 ? "ball" : "balls"}
            {scoreboard.required_rate != null && (
              <>
                {" "}
                (RRR <strong>{scoreboard.required_rate}</strong>)
              </>
            )}
          </p>
        )}

      {scoreboard.result && (
        <div className="result-banner" role="status">
          {scoreboard.result} · Demo resets automatically in a few seconds
        </div>
      )}

      {scoreboard.innings_1 && scoreboard.innings === 2 && (
        <p className="prev-innings">
          1st innings: {scoreboard.innings_1.team}{" "}
          <strong>
            {scoreboard.innings_1.runs}/{scoreboard.innings_1.wickets}
          </strong>{" "}
          ({scoreboard.innings_1.overs} ov)
        </p>
      )}

      {scoreboard.last_6?.length > 0 && (
        <div className="last6-row">
          <span className="last6-label">This spell:</span>
          <div className="last6" aria-label="Last six deliveries">
            {scoreboard.last_6.map((b) => {
              const badge = ballBadge(b);
              return (
                <span
                  key={b.seq}
                  className={`ball-chip ${badge.cls}`}
                  title={`${b.ball_label}: ${b.bowler} to ${b.batter}`}
                >
                  {badge.text}
                </span>
              );
            })}
          </div>
        </div>
      )}

      {summaries?.length > 0 && (
        <div className="summary-strip" aria-label="AI innings summaries">
          {summaries.map((s) => (
            <div key={s.innings} className="summary-box">
              <div className="summary-title">
                Innings {s.innings} AI Highlights
              </div>
              <ul className="summary-list">
                {s.highlights.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}

      {isAdmin && (
        <div className="admin-bar" aria-label="Admin simulator controls">
          <span className="admin-tag">Admin</span>
          <button
            type="button"
            className="btn-ghost-sm"
            disabled={adminBusy}
            onClick={() => onAdminSimulate(null)}
          >
            +1 Ball
          </button>
          <button
            type="button"
            className="btn-ghost-sm"
            disabled={adminBusy}
            onClick={() =>
              onAdminSimulate({ runs_off_bat: 6, extras: 0, is_wicket: false })
            }
          >
            Force 6
          </button>
          <button
            type="button"
            className="btn-ghost-sm danger-outline"
            disabled={adminBusy}
            onClick={() =>
              onAdminSimulate({
                runs_off_bat: 0,
                extras: 0,
                is_wicket: true,
                wicket_type: "caught",
              })
            }
          >
            Force Wicket
          </button>
        </div>
      )}
    </section>
  );
}