function fmtFixed(val, digits = 2) {
  if (val == null || Number.isNaN(Number(val))) return "0.00";
  return Number(val).toFixed(digits);
}

export default function Scorecard({
  scoreboard,
  selectedInnings,
  onSelectInnings,
}) {
  if (!scoreboard?.scorecards) {
    return (
      <div className="card panel-card">
        <h2 className="section-title mb-sm">Scorecard</h2>
        <p className="empty-state">Loading scorecard…</p>
      </div>
    );
  }

  const inn1Card = scoreboard.scorecards["1"];
  const inn2Card = scoreboard.scorecards["2"];

  const inn1Team =
    inn1Card?.batting_team ||
    (scoreboard.innings === 1 ? scoreboard.batting_team : scoreboard.bowling_team);
  const inn2Team =
    inn2Card?.batting_team ||
    (scoreboard.innings === 2 ? scoreboard.batting_team : scoreboard.bowling_team);

  const activeInnings = selectedInnings === 2 ? 2 : 1;
  const card = scoreboard.scorecards[String(activeInnings)] || null;

  return (
    <div className="card panel-card">
      <div className="panel-head sc-head">
        <h2 className="section-title">Scorecard</h2>
        <div
          className="innings-toggle"
          role="group"
          aria-label="Select innings scorecard"
        >
          <button
            type="button"
            className={`inn-pill ${activeInnings === 1 ? "active" : ""}`}
            aria-pressed={activeInnings === 1}
            onClick={() => onSelectInnings(1)}
          >
            {inn1Team} (1st)
          </button>
          <button
            type="button"
            className={`inn-pill ${activeInnings === 2 ? "active" : ""} ${!inn2Card ? "inn-pending" : ""}`}
            aria-pressed={activeInnings === 2}
            onClick={() => onSelectInnings(2)}
          >
            {inn2Team} (2nd)
          </button>
        </div>
      </div>

      {!card ? (
        <p className="empty-state">
          2nd innings ({inn2Team}) has not started yet.
        </p>
      ) : (
        <>
          <div className="sc-summary-bar">
            <div>
              <strong className="sc-team">{card.batting_team}</strong>{" "}
              <span className="sc-total-inline">
                {card.runs}/{card.wickets} ({card.overs} ov)
              </span>
            </div>
            <span className="sc-meta-right">
              RR <strong>{fmtFixed(card.run_rate, 2)}</strong> ·{" "}
              <span className={`sc-state ${card.completed ? "done" : "live"}`}>
                {card.completed ? "Completed" : "Batting"}
              </span>
            </span>
          </div>

          <div className="table-wrap mt-sm">
            <table className="sc-table">
              <caption className="sr-only">
                {card.batting_team} innings {card.innings} batting scorecard
              </caption>
              <thead>
                <tr>
                  <th scope="col">Batter</th>
                  <th scope="col" className="num">R</th>
                  <th scope="col" className="num">B</th>
                  <th scope="col" className="num">4s</th>
                  <th scope="col" className="num">6s</th>
                  <th scope="col" className="num">SR</th>
                </tr>
              </thead>
              <tbody>
                {card.batting.map((row) => (
                  <tr
                    key={row.name}
                    className={
                      row.on_strike
                        ? "sc-row-striker"
                        : row.is_active
                        ? "sc-row-active"
                        : ""
                    }
                  >
                    <td>
                      <div className="sc-player">
                        {row.name}
                        {row.on_strike && <span className="strike-star">*</span>}
                      </div>
                      <div className="sc-dismissal">{row.dismissal}</div>
                    </td>
                    <td className="num"><strong>{row.runs}</strong></td>
                    <td className="num">{row.balls}</td>
                    <td className="num">{row.fours}</td>
                    <td className="num">{row.sixes}</td>
                    <td className="num">{fmtFixed(row.strike_rate, 1)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr className="sc-extras-row">
                  <td>Extras</td>
                  <td colSpan={5} className="sc-extras-val">
                    <strong>{card.extras.total}</strong>{" "}
                    <span className="muted-xs">
                      (w {card.extras.wides}, nb {card.extras.noballs}, lb{" "}
                      {card.extras.legbyes}, b {card.extras.byes})
                    </span>
                  </td>
                </tr>
                <tr className="sc-total-row">
                  <td>Total</td>
                  <td colSpan={5} className="sc-extras-val">
                    <strong>
                      {card.runs}/{card.wickets}
                    </strong>{" "}
                    <span className="muted-xs">
                      ({card.overs} ov, RR {fmtFixed(card.run_rate, 2)})
                    </span>
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>

          {card.yet_to_bat.length > 0 && (
            <div className="sc-block">
              <h3 className="sub-title">
                {card.completed ? "Did not bat" : "Yet to bat"}
              </h3>
              <p className="sc-ytb">{card.yet_to_bat.join(", ")}</p>
            </div>
          )}

          {card.fow.length > 0 && (
            <div className="sc-block">
              <h3 className="sub-title">Fall of wickets</h3>
              <div className="fow-list">
                {card.fow.map((w) => (
                  <span key={w.wicket_no} className="fow-chip">
                    <strong>
                      {w.wicket_no}-{w.score}
                    </strong>{" "}
                    {w.batter} ({w.overs})
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="sc-block">
            <h3 className="sub-title">Bowling · {card.bowling_team}</h3>
            {card.bowling.length === 0 ? (
              <p className="empty-state">No deliveries bowled yet.</p>
            ) : (
              <div className="table-wrap">
                <table className="sc-table">
                  <caption className="sr-only">
                    {card.bowling_team} innings {card.innings} bowling figures
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Bowler</th>
                      <th scope="col" className="num">O</th>
                      <th scope="col" className="num">M</th>
                      <th scope="col" className="num">R</th>
                      <th scope="col" className="num">W</th>
                      <th scope="col" className="num">ECON</th>
                    </tr>
                  </thead>
                  <tbody>
                    {card.bowling.map((row) => (
                      <tr
                        key={row.name}
                        className={row.is_current ? "sc-row-active" : ""}
                      >
                        <td className="sc-player">
                          {row.name}
                          {row.is_current && <span className="strike-star">*</span>}
                        </td>
                        <td className="num">{row.overs}</td>
                        <td className="num">{row.maidens}</td>
                        <td className="num">{row.runs}</td>
                        <td className="num"><strong>{row.wickets}</strong></td>
                        <td className="num">{fmtFixed(row.economy, 2)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}