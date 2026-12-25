from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    name = Column(String(120), nullable=False)
    role = Column(String(16), nullable=False, default="fan")  # "fan" or "admin"
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Match(Base):
    __tablename__ = "matches"

    id = Column(String(64), primary_key=True)  # e.g., "demo"
    team_a = Column(String(64), nullable=False)
    team_b = Column(String(64), nullable=False)
    batting_first = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False, default="live")  # live, completed
    innings = Column(Integer, nullable=False, default=1)
    max_overs = Column(Integer, nullable=False, default=20)
    target = Column(Integer, nullable=True)
    current_seq = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    toss_winner = Column(String(20), nullable=True)
    toss_decision = Column(String(10), nullable=True)


class Ball(Base):
    __tablename__ = "balls"
    __table_args__ = (
        # Guarantees no duplicate seq numbers per match + fast WHERE seq > X replay
        UniqueConstraint("match_id", "seq", name="uq_balls_match_seq"),
    )

    id = Column(Integer, primary_key=True)
    match_id = Column(
        String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False
    )
    seq = Column(Integer, nullable=False)
    innings = Column(Integer, nullable=False)
    over_no = Column(Integer, nullable=False)        # 1-indexed (Over 1 = balls 1..6)
    ball_in_over = Column(Integer, nullable=False)   # Legal ball count inside over (0..6)
    is_legal = Column(Boolean, nullable=False, default=True)
    runs_off_bat = Column(Integer, nullable=False, default=0)
    extras = Column(Integer, nullable=False, default=0)
    extra_type = Column(String(16), nullable=True)   # wide, noball, bye, legbye, or None
    is_wicket = Column(Boolean, nullable=False, default=False)
    wicket_type = Column(String(32), nullable=True)  # bowled, caught, lbw, runout...
    batter = Column(String(80), nullable=False)
    bowler = Column(String(80), nullable=False)
    commentary = Column(Text, nullable=True)         # Filled asynchronously by Groq
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        # Database-level guard: one prediction per fan per over per innings
        UniqueConstraint(
            "match_id", "user_id", "innings", "over_no", name="uq_pred_user_over"
        ),
    )

    id = Column(Integer, primary_key=True)
    match_id = Column(
        String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    innings = Column(Integer, nullable=False)
    over_no = Column(Integer, nullable=False)
    bucket = Column(String(8), nullable=False)       # "0-5", "6-10", "11+"
    points = Column(Integer, nullable=True)          # null until over finishes (0, 3, or 10)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True)
    match_id = Column(
        String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    user_name = Column(String(120), nullable=False)
    text = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class InningsSummary(Base):
    __tablename__ = "innings_summaries"
    __table_args__ = (
        UniqueConstraint("match_id", "innings", name="uq_summary_match_innings"),
    )

    id = Column(Integer, primary_key=True)
    match_id = Column(
        String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False
    )
    innings = Column(Integer, nullable=False)
    highlights_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())