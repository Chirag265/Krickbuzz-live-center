import { useState } from "react";
import { apiRequest } from "../api";

const BUCKET_OPTIONS = [
  { value: "0-5", label: "0–5 runs", hint: "Tight over" },
  { value: "6-10", label: "6–10 runs", hint: "Steady scoring" },
  { value: "11+", label: "11+ runs", hint: "Big over" },
];

export default function PredictionPanel({
  matchId,
  scoreboard,
  user,
  token,
  predictions,
  onPredicted,
  onNeedAuth,
}) {
  const [selected, setSelected] = useState("6-10");
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState(null); // { type: "ok" | "error", text }

  const innings = scoreboard?.innings ?? 1;
  const nextOver = scoreboard?.next_predictable_over ?? null;
  const existingForNext = nextOver
    ? predictions.find((p) => p.innings === innings && p.over === nextOver)
    : null;

  async function handleSubmit(e) {
    e.preventDefault();
    if (!user || !token) {
      onNeedAuth("login");
      return;
    }
    if (!nextOver) return;

    setSubmitting(true);
    setFeedback(null);
    try {
      const data = await apiRequest(`/api/matches/${encodeURIComponent(matchId)}/predictions`, {
        method: "POST",
        token,
        body: { innings, over: nextOver, bucket: selected },
      });
      setFeedback({
        type: "ok",
        text: `Locked in ${selected} runs for Over ${nextOver} (Innings ${innings}).`,
      });
      onPredicted(data.prediction);
    } catch (err) {
      setFeedback({ type: "error", text: err.message });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="card panel-card">
      <div className="panel-head">
        <h2 className="section-title">Over Prediction</h2>
        {nextOver && (
          <span className="pill-subtle">
            Inn {innings} · Over {nextOver}
          </span>
        )}
      </div>

      <p className="muted-sm">
        Pick the run bucket before the over starts. <strong>10 pts</strong> exact,{" "}
        <strong>3 pts</strong> adjacent bucket.
      </p>

      {!nextOver ? (
        <p className="empty-state">
          No upcoming over available right now (final over or innings wrap-up).
        </p>
      ) : existingForNext ? (
        <div className="info-banner" role="status">
          Prediction locked for <strong>Over {nextOver}</strong>: you picked{" "}
          <strong>{existingForNext.bucket} runs</strong>. Scored automatically when the
          over ends.
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="pred-form">
          <div className="bucket-grid" role="group" aria-label="Runs bucket options">
            {BUCKET_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                className={`bucket-btn ${selected === opt.value ? "active" : ""}`}
                aria-pressed={selected === opt.value}
                onClick={() => setSelected(opt.value)}
              >
                <span className="bucket-value">{opt.label}</span>
                <span className="bucket-hint">{opt.hint}</span>
              </button>
            ))}
          </div>

          <button type="submit" className="btn-primary" disabled={submitting}>
            {!user
              ? "Log in to predict"
              : submitting
              ? "Locking prediction…"
              : `Lock ${selected} for Over ${nextOver}`}
          </button>
        </form>
      )}

      {feedback && (feedback.type === "error" || !existingForNext) && (
        <div
          className={feedback.type === "error" ? "error-banner mt-sm" : "success-banner mt-sm"}
          role={feedback.type === "error" ? "alert" : "status"}
        >
          {feedback.text}
        </div>
      )}

      <div className="sub-section">
        <h3 className="sub-title">Your Picks</h3>
        {!user ? (
          <p className="empty-state">Log in to track your predictions and points.</p>
        ) : predictions.length === 0 ? (
          <p className="empty-state">No predictions placed yet for this match.</p>
        ) : (
          <ul className="picks-list">
            {[...predictions].reverse().map((p) => (
              <li key={p.id} className="pick-row">
                <span>
                  Inn {p.innings} · Over {p.over} — <strong>{p.bucket}</strong>
                </span>
                <span
                  className={`points-pill ${
                    p.points === 10
                      ? "hit"
                      : p.points === 3
                      ? "near"
                      : p.points === 0
                      ? "miss"
                      : "pending"
                  }`}
                >
                  {p.points == null ? "Pending" : `+${p.points} pts`}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}