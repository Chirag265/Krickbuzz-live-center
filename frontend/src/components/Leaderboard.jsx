export default function Leaderboard({ rows, currentUserId, loading, lastScoredEvent }) {
  return (
    <div className="card panel-card">
      <div className="panel-head">
        <h2 className="section-title">Leaderboard</h2>
        <span className="muted-xs">{rows.length} fan{rows.length === 1 ? "" : "s"}</span>
      </div>

      {lastScoredEvent && (
        <div className="success-banner mb-sm" role="status" aria-live="polite">
          Over {lastScoredEvent.over} (Inn {lastScoredEvent.innings}) finished with{" "}
          <strong>{lastScoredEvent.actual_runs} runs</strong> — leaderboard updated!
        </div>
      )}

      {loading && rows.length === 0 ? (
        <p className="empty-state">Loading standings…</p>
      ) : rows.length === 0 ? (
        <p className="empty-state">
          No predictions scored yet. Place a pick in the Predict tab to take #1!
        </p>
      ) : (
        <div className="table-wrap">
          <table className="lb-table">
            <caption className="sr-only">Match prediction leaderboard</caption>
            <thead>
              <tr>
                <th scope="col">#</th>
                <th scope="col">Fan</th>
                <th scope="col">Exact</th>
                <th scope="col" className="num">Pts</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const isMe = currentUserId != null && r.user_id === currentUserId;
                return (
                  <tr key={r.user_id} className={isMe ? "is-me" : ""}>
                    <td className="rank-cell">{r.rank}</td>
                    <td>
                      {r.name} {isMe && <span className="you-tag">You</span>}
                    </td>
                    <td className="muted-xs">
                      {r.exact_hits}/{r.scored_predictions}
                    </td>
                    <td className="num">
                      <strong>{r.total_points}</strong>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}