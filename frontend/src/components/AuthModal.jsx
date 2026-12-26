import { memo, useCallback, useEffect, useRef, useState } from "react";
import { apiRequest } from "../api";

function AuthModal({ open, initialMode = "login", onClose, onSuccess }) {
  const [mode, setMode] = useState(initialMode); // "login" | "signup"
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const modalRef = useRef(null);
  const firstInputRef = useRef(null);
  const onCloseRef = useRef(onClose);
  const wasOpenRef = useRef(false);
  const focusTimerRef = useRef(null);

  const scheduleFirstInputFocus = useCallback(() => {
    clearTimeout(focusTimerRef.current);
    focusTimerRef.current = setTimeout(() => {
      const active = document.activeElement;
      const alreadyInInput =
        active?.tagName === "INPUT" && modalRef.current?.contains(active);
      if (!alreadyInInput) {
        firstInputRef.current?.focus();
      }
    }, 20);
  }, []);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    return () => clearTimeout(focusTimerRef.current);
  }, []);

  // Runs strictly on the false -> true open transition, never on live WS re-renders
  useEffect(() => {
    if (!open) {
      clearTimeout(focusTimerRef.current);
      wasOpenRef.current = false;
      return;
    }

    if (!wasOpenRef.current) {
      wasOpenRef.current = true;
      setMode(initialMode);
      setError("");
      scheduleFirstInputFocus();
    }
  }, [open, initialMode, scheduleFirstInputFocus]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e) => {
      if (e.key === "Escape") onCloseRef.current?.();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  if (!open) return null;

  function switchMode(nextMode) {
    setMode(nextMode);
    setError("");
    scheduleFirstInputFocus();
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const endpoint = mode === "signup" ? "/api/auth/signup" : "/api/auth/login";
      const payload =
        mode === "signup"
          ? { name: name.trim(), email: email.trim(), password }
          : { email: email.trim(), password };
      const data = await apiRequest(endpoint, { method: "POST", body: payload });
      setPassword("");
      onSuccess(data.token, data.user);
      onCloseRef.current?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onCloseRef.current?.();
      }}
    >
      <div
        ref={modalRef}
        className="modal-card"
        role="dialog"
        aria-modal="true"
        aria-labelledby="auth-modal-title"
      >
        <div className="modal-header">
          <h2 id="auth-modal-title">
            {mode === "signup" ? "Create fan account" : "Log in to Krikbuzz Live"}
          </h2>
          <button
            type="button"
            className="icon-btn"
            onClick={() => onCloseRef.current?.()}
            aria-label="Close dialog"
          >
            ✕
          </button>
        </div>

        <p className="muted-sm">
          Sign in to lock over predictions, climb the leaderboard, and join live fan chat.
        </p>

        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="stack-form">
          {mode === "signup" && (
            <label key="name-field" className="field">
              <span>Name</span>
              <input
                ref={firstInputRef}
                type="text"
                required
                maxLength={120}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Chirag Sharma"
                autoComplete="name"
              />
            </label>
          )}

          <label key="email-field" className="field">
            <span>Email</span>
            <input
              ref={mode === "login" ? firstInputRef : undefined}
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="fan@example.com"
              autoComplete="email"
            />
          </label>

          <label key="password-field" className="field">
            <span>Password</span>
            <input
              type="password"
              required
              minLength={mode === "signup" ? 6 : 1}
              maxLength={72}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={mode === "signup" ? "At least 6 characters" : "Your password"}
              autoComplete={mode === "signup" ? "new-password" : "current-password"}
            />
          </label>

          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting
              ? "Please wait…"
              : mode === "signup"
              ? "Create account"
              : "Log in"}
          </button>
        </form>

        <div className="modal-switch">
          {mode === "login" ? (
            <>
              New here?{" "}
              <button
                type="button"
                className="link-btn"
                onClick={() => switchMode("signup")}
              >
                Create an account
              </button>
            </>
          ) : (
            <>
              Already have an account?{" "}
              <button
                type="button"
                className="link-btn"
                onClick={() => switchMode("login")}
              >
                Log in
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export default memo(AuthModal);