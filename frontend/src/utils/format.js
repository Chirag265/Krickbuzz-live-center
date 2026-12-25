export function ballBadge(ball) {
  if (ball.is_wicket) return { text: "W", cls: "wicket" };
  if (ball.extra_type === "wide") return { text: `${ball.extras}wd`, cls: "extra" };
  if (ball.extra_type === "noball") return { text: `${ball.total_runs}nb`, cls: "extra" };
  if (ball.extra_type === "legbye") return { text: `${ball.extras}lb`, cls: "extra" };
  if (ball.extra_type === "bye") return { text: `${ball.extras}b`, cls: "extra" };
  if (ball.runs_off_bat === 6) return { text: "6", cls: "six" };
  if (ball.runs_off_bat === 4) return { text: "4", cls: "four" };
  return { text: String(ball.total_runs), cls: "" };
}

export function formatTime(iso) {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return "";
  }
}