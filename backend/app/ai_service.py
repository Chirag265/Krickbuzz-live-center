import json
import logging
import re
import time

import httpx

from app.config import settings
from app.models import Ball, Match
from app.scorecard import _innings_teams, compute_innings_stats, compute_scoreboard, serialize_ball

logger = logging.getLogger("krikbuzz.ai")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

_groq_client: httpx.AsyncClient | None = None


def _get_groq_client() -> httpx.AsyncClient:
    global _groq_client
    if _groq_client is None or _groq_client.is_closed:
        _groq_client = httpx.AsyncClient(
            timeout=httpx.Timeout(6.0, connect=3.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
    return _groq_client


async def close_groq_client() -> None:
    global _groq_client
    if _groq_client is not None and not _groq_client.is_closed:
        await _groq_client.aclose()
        _groq_client = None


# Fast word-boundary fallback filter (catches blatant abuse even if Groq times out)
_ABUSE_PATTERN = re.compile(
    r"\b("
    r"fuck|fucking|fucker|shit|bitch|asshole|bastard|dickhead|motherfucker|"
    r"cunt|slut|whore|rape|kill yourself|kys|idiot|moron|"
    r"madarchod|behenchod|bhosdike|chutiya|gandu|harami|randi|mc|bc"
    r")\b",
    re.IGNORECASE,
)

_last_llm_commentary_ts: float = 0.0
_COMMENTARY_COOLDOWN_SEC: float = 12.0  # ~5 RPM max; reserves quota for Ask AI & chat


def _groq_configured() -> bool:
    return bool(settings.GROQ_API_KEY) and settings.GROQ_API_KEY != "your-groq-api-key"


async def _call_groq(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.2,
    max_tokens: int = 160,
    timeout: float = 6.0,
) -> str | None:
    if not _groq_configured():
        return None

    headers = {
        "Authorization": f"Bearer {settings.GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    is_qwen = settings.GROQ_MODEL.startswith("qwen/")
    is_gpt_oss = settings.GROQ_MODEL.startswith("openai/gpt-oss")

    payload: dict = {
        "model": settings.GROQ_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_completion_tokens": max(max_tokens, 256) if is_gpt_oss else max_tokens,
    }
    if is_qwen:
        payload["reasoning_effort"] = "none"
    elif is_gpt_oss:
        payload["reasoning_effort"] = "low"
        payload["reasoning_format"] = "hidden"

    try:
        client = _get_groq_client()
        resp = await client.post(GROQ_URL, headers=headers, json=payload, timeout=timeout)
        if resp.status_code != 200:
            logger.warning("Groq API returned %d: %s", resp.status_code, resp.text[:200])
            return None
        data = resp.json()
        content = data["choices"][0]["message"].get("content") or ""
        cleaned = content.strip()
        return cleaned or None
    except Exception as exc:
        logger.warning("Groq request failed: %s", exc)
        return None


# --- 1. Grounded 1-Line Ball Commentary (M6a) ---

def _fallback_commentary(ball: dict) -> str:
    batter = ball["batter"]
    bowler = ball["bowler"]
    label = ball["ball_label"]

    if ball["is_wicket"]:
        wtype = (ball.get("wicket_type") or "out").strip()
        if wtype.lower() == "run out":
            return f"{label} RUN OUT! {batter} is caught short of the crease!"
        return f"{label} WICKET! {batter} is {wtype} off {bowler}!"
    if ball["extra_type"] == "wide":
        return f"{label} Wide bowled by {bowler}, {ball['extras']} extra added."
    if ball["extra_type"] == "noball":
        extra_note = f" and {ball['runs_off_bat']} off the bat" if ball["runs_off_bat"] else ""
        return f"{label} No-ball from {bowler}{extra_note}."
    if ball["extra_type"] in ("bye", "legbye"):
        return f"{label} {ball['extras']} {ball['extra_type']} taken off {bowler}."

    runs = ball["runs_off_bat"]
    if runs == 6:
        return f"{label} SIX! {batter} clears the ropes off {bowler}."
    if runs == 4:
        return f"{label} FOUR! {batter} finds the boundary off {bowler}."
    if runs == 0:
        return f"{label} Dot ball, tight delivery from {bowler} to {batter}."
    return f"{label} {runs} run{'s' if runs > 1 else ''} taken by {batter} off {bowler}."


async def generate_ball_commentary(ball: dict, scoreboard: dict) -> str:
    global _last_llm_commentary_ts
    now = time.monotonic()
    min_gap = 4.0 if ball["is_wicket"] else _COMMENTARY_COOLDOWN_SEC
    if not _groq_configured() or (now - _last_llm_commentary_ts) < min_gap:
        return _fallback_commentary(ball)

    _last_llm_commentary_ts = now
    facts = {
        "ball": ball["ball_label"],
        "innings": ball["innings"],
        "batting_team": scoreboard["batting_team"],
        "batter": ball["batter"],
        "bowler": ball["bowler"],
        "runs_off_bat": ball["runs_off_bat"],
        "extras": ball["extras"],
        "extra_type": ball["extra_type"],
        "is_wicket": ball["is_wicket"],
        "wicket_type": ball["wicket_type"],
        "score_after_ball": f"{scoreboard['runs']}/{scoreboard['wickets']}",
        "overs_after_ball": scoreboard["overs"],
    }
    system_prompt = (
        "You are a crisp T20 cricket commentator. Write EXACTLY ONE lively sentence "
        "(max 18 words) describing ONLY the delivery facts provided. "
        "Do NOT invent shot directions, speeds, records, milestones, or crowd events."
    )
    text = await _call_groq(
        system_prompt=system_prompt,
        user_prompt=json.dumps(facts),
        temperature=0.4,
        max_tokens=60,
        timeout=3.5,
    )
    if text:
        return re.sub(r"\s+", " ", text).strip('" ')
    return _fallback_commentary(ball)


# --- 2. Chat Moderation (M5) ---

async def is_chat_abusive(text: str) -> tuple[bool, str | None]:
    """Returns (True, reason) if message must be blocked with HTTP 422."""
    if _ABUSE_PATTERN.search(text):
        return True, "Abusive language is not allowed in fan chat."

    system_prompt = (
        "You are a strict chat moderator for a public Indian cricket match chat. "
        "Classify the user message as ABUSIVE if it contains slurs, profanity, harassment, "
        "hate speech, threats, sexual abuse, or toxic insults (in English or Hinglish). "
        "Normal sports banter like 'what a shot', 'terrible over', 'India will win' is SAFE. "
        "Reply with ONLY one word: SAFE or ABUSIVE."
    )
    verdict = await _call_groq(
        system_prompt=system_prompt,
        user_prompt=text,
        temperature=0.0,
        max_tokens=8,
        timeout=4.0,
    )
    if verdict and verdict.upper().startswith("ABUSIVE"):
        return True, "Message flagged as abusive by AI moderation."
    return False, None


# --- 3. Deterministic Fact Sheet & Grounded Q&A (M6b) ---

def _filter_batters_by_team(question: str, fact_sheet: dict) -> list[dict]:
    q = question.lower()
    team_aliases = {
        "IND": ("india", "indian", "ind"),
        "AUS": ("australia", "australian", "aussie", "aus"),
    }
    target_team = next(
        (
            code
            for code, names in team_aliases.items()
            if any(re.search(rf"\b{name}\b", q) for name in names)
        ),
        None,
    )
    batters: list[dict] = []
    for inn in (fact_sheet.get("innings_1"), fact_sheet.get("innings_2")):
        if not inn:
            continue
        if target_team and inn.get("batting_team") != target_team:
            continue
        batters.extend(inn.get("batters", []))
    return batters


def _build_match_fact_sheet(match: Match, balls: list[Ball]) -> dict:
    inn1_balls = [b for b in balls if b.innings == 1]
    inn2_balls = [b for b in balls if b.innings == 2]
    inn1 = compute_innings_stats(inn1_balls)
    inn2 = compute_innings_stats(inn2_balls)
    sb = compute_scoreboard(match, balls)

    toss_summary = (
        f"{match.toss_winner} won the toss and elected to {match.toss_decision} first."
        if match.toss_winner and match.toss_decision
        else None
    )

    def _summarize_innings(innings_no: int, stats: dict) -> dict | None:
        if stats["legal_balls"] == 0 and stats["runs"] == 0 and stats["extras"] == 0:
            return None
        bat_team, bowl_team = _innings_teams(match, innings_no)
        top_batter = (
            max(stats["batters"], key=lambda x: (x["runs"], -x["balls"]))
            if stats["batters"]
            else None
        )
        top_bowler = (
            max(stats["bowlers"], key=lambda x: (x["wickets"], -x["runs"]))
            if stats["bowlers"]
            else None
        )
        highest_over = (
            max(stats["over_totals"], key=lambda x: x["runs"])
            if stats["over_totals"]
            else None
        )
        return {
            "innings": innings_no,
            "batting_team": bat_team,
            "bowling_team": bowl_team,
            "score": f"{stats['runs']}/{stats['wickets']}",
            "runs": stats["runs"],
            "wickets": stats["wickets"],
            "overs": stats["overs"],
            "run_rate": stats["run_rate"],
            "extras": stats["extras"],
            "extras_breakdown": stats["extras_breakdown"],
            "top_scorer": top_batter,
            "top_bowler": top_bowler,
            "highest_scoring_over": highest_over,
            "batters": stats["batters"],
            "bowlers": stats["bowlers"],
            "over_totals": stats["over_totals"],
        }

    all_batters = inn1["batters"] + inn2["batters"]
    all_bowlers = inn1["bowlers"] + inn2["bowlers"]
    overall_top_scorer = (
        max(all_batters, key=lambda x: (x["runs"], -x["balls"])) if all_batters else None
    )
    overall_top_bowler = (
        max(all_bowlers, key=lambda x: (x["wickets"], -x["runs"])) if all_bowlers else None
    )

    return {
        "match_id": match.id,
        "teams": f"{match.team_a} vs {match.team_b}",
        "toss_winner": match.toss_winner,
        "toss_decision": match.toss_decision,
        "toss_summary": toss_summary,
        "status": match.status,
        "current_innings": match.innings,
        "batting_team_now": sb["batting_team"],
        "bowling_team_now": sb["bowling_team"],
        "current_score": f"{sb['runs']}/{sb['wickets']} in {sb['overs']} overs",
        "current_run_rate": sb["run_rate"],
        "target": sb["target"],
        "required_runs": sb["required_runs"],
        "required_rate": sb["required_rate"],
        "result": sb["result"],
        "total_balls_recorded": len(balls),
        "overall_top_scorer": overall_top_scorer,
        "overall_top_bowler": overall_top_bowler,
        "innings_1": _summarize_innings(1, inn1),
        "innings_2": _summarize_innings(2, inn2),
        "last_6_balls": [
            {
                "ball": b["ball_label"],
                "batter": b["batter"],
                "bowler": b["bowler"],
                "total_runs": b["total_runs"],
                "extra_type": b["extra_type"],
                "is_wicket": b["is_wicket"],
                "wicket_type": b["wicket_type"],
            }
            for b in (serialize_ball(x) for x in balls[-6:])
        ],
    }


def _fallback_answer(
    question: str,
    fact_sheet: dict,
    total_wickets: int = 0,
    run_out_wickets: int = 0,
) -> str:
    q = question.lower()

    if re.search(r"\btoss\b", q):
        if fact_sheet.get("toss_summary"):
            return fact_sheet["toss_summary"]
        return "I cannot answer that from the available match data."

    if fact_sheet["total_balls_recorded"] == 0:
        return "No deliveries have been bowled yet, so there are no match stats available."

    if any(k in q for k in ("top scorer", "highest run", "most run", "leading run", "best bat")):
        top = fact_sheet["overall_top_scorer"]
        if top:
            return (
                f"The top scorer is {top['name']} with {top['runs']} runs off "
                f"{top['balls']} balls (SR {top['strike_rate']})."
            )

    if any(
        k in q
        for k in (
            "top bowler",
            "leading wicket",
            "wicket-taker",
            "wicket taker",
            "most wicket",
            "best bowl",
            "highest wicket",
        )
    ):
        bowl = fact_sheet["overall_top_bowler"]
        if bowl and bowl["wickets"] > 0:
            unit = "wicket" if bowl["wickets"] == 1 else "wickets"
            return (
                f"The leading wicket-taker is {bowl['name']} with {bowl['wickets']} {unit} "
                f"for {bowl['runs']} runs in {bowl['overs']} overs (Econ {bowl['economy']})."
            )
        if total_wickets > 0:
            if run_out_wickets == total_wickets:
                noun = "wicket has" if total_wickets == 1 else "wickets have"
                ro = "a run out" if total_wickets == 1 else "run outs"
                verb = "is" if total_wickets == 1 else "are"
                return (
                    f"{total_wickets} {noun} fallen ({ro}), which {verb} not credited to "
                    f"bowlers — no bowler has taken a wicket yet."
                )
            return "Wickets have fallen, but no bowler has been credited with one yet."
        return "No wickets have fallen yet in this match."

    if any(k in q for k in ("most six", "highest six", "sixes")):
        batters = _filter_batters_by_team(question, fact_sheet)
        if batters:
            top = max(batters, key=lambda x: (x["sixes"], x["runs"]))
            unit = "six" if top["sixes"] == 1 else "sixes"
            return f"{top['name']} has hit the most sixes with {top['sixes']} {unit}."

    if any(k in q for k in ("most four", "highest four", "fours")):
        batters = _filter_batters_by_team(question, fact_sheet)
        if batters:
            top = max(batters, key=lambda x: (x["fours"], x["runs"]))
            unit = "four" if top["fours"] == 1 else "fours"
            return f"{top['name']} has hit the most fours with {top['fours']} {unit}."

    if re.search(r"\b(score|status|overs?|run rate)\b", q):
        return (
            f"{fact_sheet['batting_team_now']} are {fact_sheet['current_score']} "
            f"(RR {fact_sheet['current_run_rate']})."
        )

    if re.search(r"\b(target|need|needs|needed|require|requires|required)\b", q):
        if fact_sheet["target"]:
            return (
                f"Target is {fact_sheet['target']}. "
                f"{fact_sheet['batting_team_now']} need {fact_sheet['required_runs']} more runs."
            )
        return "There is no target yet because the first innings is still in progress."

    if re.search(r"\bextras?\b", q):
        inn = fact_sheet["innings_2"] or fact_sheet["innings_1"]
        if inn:
            return f"Extras in innings {inn['innings']}: {inn['extras']}."

    return "I cannot answer that from the available match data."


async def answer_match_question(match: Match, balls: list[Ball], question: str) -> str:
    fact_sheet = _build_match_fact_sheet(match, balls)
    total_wickets = sum(1 for b in balls if b.is_wicket)
    run_out_wickets = sum(
        1 for b in balls if b.is_wicket and (b.wicket_type or "").strip().lower() == "run out"
    )

    if fact_sheet["total_balls_recorded"] == 0:
        if re.search(r"\btoss\b", question.lower()):
            return fact_sheet["toss_summary"] or "I cannot answer that from the available match data."
        return "No deliveries have been bowled yet, so I cannot answer match statistics yet."

    system_prompt = (
        "You are Krikbuzz Live's factual match assistant. "
        "Answer the user's question using ONLY the JSON fact sheet provided. "
        "Copy every number exactly—never invent, guess, estimate, or add external trivia. "
        "Data NOT in the JSON (such as stadium, weather, pitch report, umpires, "
        "player ages, career records, bowling speed, shot locations, or future winners) "
        "MUST be refused clearly with: "
        "'I cannot answer that from the available match data.' "
        "Keep answers concise (1-3 sentences)."
    )
    user_prompt = f"FACT SHEET:\n{json.dumps(fact_sheet)}\n\nQUESTION: {question}"

    answer = await _call_groq(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=0.0,
        max_tokens=180,
        timeout=8.0,
    )
    if answer:
        return answer
    return _fallback_answer(question, fact_sheet, total_wickets, run_out_wickets)


# --- 4. AI Innings Summary with 3 Highlights (G2) ---

def _fallback_highlights(inn_stats: dict, bat_team: str, bowl_team: str) -> list[str]:
    highlights = [
        f"{bat_team} finished on {inn_stats['runs']}/{inn_stats['wickets']} in {inn_stats['overs']} overs (RR {inn_stats['run_rate']})."
    ]
    if inn_stats["batters"]:
        top = max(inn_stats["batters"], key=lambda x: (x["runs"], -x["balls"]))
        highlights.append(
            f"Top scorer: {top['name']} scored {top['runs']} off {top['balls']} balls ({top['fours']} fours, {top['sixes']} sixes)."
        )
    if inn_stats["bowlers"]:
        bowl = max(inn_stats["bowlers"], key=lambda x: (x["wickets"], -x["runs"]))
        if bowl["wickets"] > 0:
            highlights.append(
                f"Pick of the {bowl_team} bowlers: {bowl['name']} took {bowl['wickets']}/{bowl['runs']} in {bowl['overs']} overs."
            )
        else:
            highlights.append(
                f"Bowling figure for {bowl_team}: {bowl['name']} returned 0/{bowl['runs']} in {bowl['overs']} overs."
            )
    return highlights[:3]


async def generate_innings_highlights(match: Match, balls: list[Ball], innings: int) -> list[str]:
    inn_balls = [b for b in balls if b.innings == innings]
    stats = compute_innings_stats(inn_balls)
    bat_team, bowl_team = _innings_teams(match, innings)

    summary_facts = {
        "innings": innings,
        "batting_team": bat_team,
        "bowling_team": bowl_team,
        "score": f"{stats['runs']}/{stats['wickets']}",
        "overs": stats["overs"],
        "run_rate": stats["run_rate"],
        "extras": stats["extras"],
        "top_batter": max(stats["batters"], key=lambda x: (x["runs"], -x["balls"])) if stats["batters"] else None,
        "top_bowler": max(stats["bowlers"], key=lambda x: (x["wickets"], -x["runs"])) if stats["bowlers"] else None,
        "highest_over": max(stats["over_totals"], key=lambda x: x["runs"]) if stats["over_totals"] else None,
    }
    system_prompt = (
        "Return a valid JSON array of EXACTLY 3 short highlight strings summarizing this cricket innings. "
        "Use ONLY numbers present in the JSON. No markdown, no extra text—just the JSON array."
    )
    raw = await _call_groq(
        system_prompt=system_prompt,
        user_prompt=json.dumps(summary_facts),
        temperature=0.2,
        max_tokens=180,
        timeout=7.0,
    )
    if raw:
        try:
            cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            parsed = json.loads(cleaned)
            if isinstance(parsed, list):
                items = [str(item).strip() for item in parsed[:3] if str(item).strip()]
                if len(items) == 3:
                    return items
        except Exception:
            pass

    return _fallback_highlights(stats, bat_team, bowl_team)