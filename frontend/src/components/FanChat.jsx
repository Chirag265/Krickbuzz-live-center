import { useEffect, useRef, useState } from "react";
import { apiRequest } from "../api";
import { formatTime } from "../utils/format";

export default function FanChat({
  matchId,
  messages,
  user,
  token,
  loading,
  error,
  onMessageSent,
  onNeedAuth,
}) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const endRef = useRef(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [messages.length]);

  async function handleSubmit(e) {
    e.preventDefault();
    if (!user || !token) {
      onNeedAuth("login");
      return;
    }
    const trimmed = text.trim();
    if (!trimmed) return;

    setSending(true);
    setSendError("");
    try {
      const data = await apiRequest(`/api/matches/${encodeURIComponent(matchId)}/chat`, {
        method: "POST",
        token,
        body: { text: trimmed },
      });
      setText("");
      if (data?.message) onMessageSent(data.message);
    } catch (err) {
      // Highlights HTTP 422 moderation blocks and HTTP 429 rate-limit warnings clearly
      setSendError(
        err.status === 422
          ? `Blocked by moderation: ${err.message}`
          : err.status === 429
          ? `Slow down: ${err.message}`
          : err.message
      );
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="card panel-card chat-panel">
      <div className="panel-head">
        <h2 className="section-title">Fan Chat</h2>
        <span className="muted-xs">AI moderated · 5 msgs / 10s</span>
      </div>

      {error && (
        <div className="error-banner mb-sm" role="alert">
          {error}
        </div>
      )}

      <div className="chat-scroll" aria-live="polite" aria-label="Chat messages">
        {loading && messages.length === 0 ? (
          <p className="empty-state">Loading chat…</p>
        ) : messages.length === 0 ? (
          <p className="empty-state">No messages yet. Start the match banter!</p>
        ) : (
          messages.map((m) => {
            const isMine = user && m.user_id === user.id;
            return (
              <div key={m.id} className={`chat-bubble ${isMine ? "mine" : ""}`}>
                <div className="chat-meta">
                  <strong>{isMine ? "You" : m.user_name}</strong>
                  <span>{formatTime(m.created_at)}</span>
                </div>
                <p className="chat-text">{m.text}</p>
              </div>
            );
          })
        )}
        <div ref={endRef} />
      </div>

      {sendError && (
        <div className="error-banner mt-sm" role="alert">
          {sendError}
        </div>
      )}

      <form onSubmit={handleSubmit} className="chat-form">
        <label htmlFor="fan-chat-input" className="sr-only">
          Chat message
        </label>
        <input
          id="fan-chat-input"
          type="text"
          maxLength={500}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={user ? "Say something about the match…" : "Log in to chat…"}
          disabled={!user || sending}
        />
        {user ? (
          <button type="submit" className="btn-primary-sm" disabled={sending || !text.trim()}>
            {sending ? "…" : "Send"}
          </button>
        ) : (
          <button
            type="button"
            className="btn-primary-sm"
            onClick={() => onNeedAuth("login")}
          >
            Log in
          </button>
        )}
      </form>
    </div>
  );
}