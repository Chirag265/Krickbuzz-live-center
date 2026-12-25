export default function CreaseStrip({ scoreboard }) {
  const crease = scoreboard?.crease;
  if (!crease) return null;

  const { striker, non_striker: nonStriker, bowler } = crease;
  const label = scoreboard.status === "completed" ? "Final crease" : "At crease";

  return (
    <section className="card crease-strip" aria-label="Current players at the crease">
      <div className="crease-group">
        <span className="crease-label">{label}</span>
        <div className="crease-players">
          <span className={`crease-batter ${striker.on_strike ? "striker" : ""}`}>
            {striker.name}
            {striker.on_strike ? "*" : ""}{" "}
            <strong>
              {striker.runs} ({striker.balls})
            </strong>
          </span>
          <span className="crease-sep" aria-hidden="true">·</span>
          <span className="crease-batter">
            {nonStriker.name}{" "}
            <strong>
              {nonStriker.runs} ({nonStriker.balls})
            </strong>
          </span>
        </div>
      </div>

      <div className="crease-group crease-bowler-group">
        <span className="crease-label">Bowling</span>
        <span className="crease-bowler">
          {bowler.name}{" "}
          <strong>
            {bowler.wickets}/{bowler.runs} ({bowler.overs})
          </strong>
        </span>
      </div>
    </section>
  );
}