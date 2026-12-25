import { useEffect, useRef, useState } from "react";
import { apiRequest } from "../api";

const QUICK_QUESTIONS = [
  "Who is the top scorer?",
  "Who is the leading wicket-taker?",
  "What is the current score and run rate?",
  "Who won the toss?",
];

function getSpeechConstructor() {
  if (typeof window === "undefined") return null;
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

export default function AskMatch({ matchId }) {
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState([]); // [{ id, q, a }]
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [listening, setListening] = useState(false);

  const recognitionRef = useRef(null);
  const speechSupported = Boolean(getSpeechConstructor());

  useEffect(() => {
    setHistory([]);
    setError("");
    return () => {
      recognitionRef.current?.abort();
    };
  }, [matchId]);

  async function askQuestion(rawText) {
    const q = rawText.trim();
    if (!q || loading) return;

    setLoading(true);
    setError("");
    try {
      const data = await apiRequest(`/api/matches/${encodeURIComponent(matchId)}/ask`, {
        method: "POST",
        body: { question: q },
      });
      setHistory((prev) => [
        { id: `${Date.now()}-${prev.length}`, q, a: data.answer },
        ...prev,
      ]);
      setQuestion("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    askQuestion(question);
  }

  function toggleVoice() {
    const SpeechRec = getSpeechConstructor();
    if (!SpeechRec) return;

    if (listening) {
      recognitionRef.current?.stop();
      setListening(false);
      return;
    }

    setError("");
    const rec = new SpeechRec();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    recognitionRef.current = rec;

    rec.onstart = () => setListening(true);
    rec.onend = () => setListening(false);
    rec.onerror = (event) => {
      setListening(false);
      if (event.error !== "aborted") {
        setError(`Voice input unavailable (${event.error}). Try typing your question.`);
      }
    };
    rec.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript || "";
      if (transcript) {
        setQuestion(transcript);
        askQuestion(transcript);
      }
    };

    try {
      rec.start();
    } catch {
      setListening(false);
    }
  }

  return (
    <div className="card panel-card">
      <div className="panel-head">
        <h2 className="section-title">Ask the Match</h2>
        <span className="muted-xs">Grounded in live DB stats</span>
      </div>

      <p className="muted-sm">
        Ask about scorers, bowlers, overs, or target. Questions outside recorded ball data
        are refused instead of guessed.
      </p>

      <div className="chip-row" role="group" aria-label="Suggested questions">
        {QUICK_QUESTIONS.map((q) => (
          <button
            key={q}
            type="button"
            className="prompt-chip"
            disabled={loading}
            onClick={() => askQuestion(q)}
          >
            {q}
          </button>
        ))}
      </div>

      <form onSubmit={handleSubmit} className="chat-form mt-sm">
        <label htmlFor="ask-match-input" className="sr-only">
          Ask a match question
        </label>
        <input
          id="ask-match-input"
          type="text"
          maxLength={300}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="e.g. Who hit the most sixes?"
          disabled={loading}
        />
        {speechSupported && (
          <button
            type="button"
            className={`mic-btn ${listening ? "listening" : ""}`}
            onClick={toggleVoice}
            aria-label={listening ? "Stop voice input" : "Ask by voice"}
            aria-pressed={listening}
            title={listening ? "Listening… click to stop" : "Ask by voice"}
          >
            {listening ? "Stop" : "Mic"}
          </button>
        )}
        <button type="submit" className="btn-primary-sm" disabled={loading || !question.trim()}>
          {loading ? "…" : "Ask"}
        </button>
      </form>

      {listening && (
        <p className="muted-xs mt-xs" role="status" aria-live="polite">
          Listening for your cricket question…
        </p>
      )}

      {error && (
        <div className="error-banner mt-sm" role="alert">
          {error}
        </div>
      )}

      <div className="qa-list">
        {history.length === 0 ? (
          <p className="empty-state">Tap a quick question above or ask your own.</p>
        ) : (
          history.map((item) => (
            <div key={item.id} className="qa-item">
              <p className="qa-q">{item.q}</p>
              <p className="qa-a">{item.a}</p>
            </div>
          ))
        )}
      </div>
    </div>
  );
}