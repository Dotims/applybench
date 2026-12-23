"""Runs with what was recorded in them, verdicts and entries of the rankings"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

NOW = sa.func.now()


def _time(name: str, **options: object) -> sa.Column[object]:
    return sa.Column(name, sa.TIMESTAMP(timezone=True), **options)  # type: ignore[arg-type]


def upgrade() -> None:
    op.create_table(
        "runs",
        sa.Column("id", sa.Text, nullable=False),
        sa.Column("suite", sa.Text, nullable=False),
        sa.Column("plan", JSONB, nullable=False),
        sa.Column("forms", sa.Integer, nullable=False),
        _time("started_at", nullable=False),
        sa.Column("paid_usd", sa.Numeric, nullable=False),
        _time("sent_at", nullable=False, server_default=NOW),
        _time("closed_at"),
        sa.PrimaryKeyConstraint("id", name="pk_runs"),
    )
    op.create_table(
        "episodes",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True)),
        sa.Column("run_id", sa.Text, nullable=False),
        sa.Column("agent", sa.Text, nullable=False),
        sa.Column("task_id", sa.Text, nullable=False),
        sa.Column("attempt", sa.Integer, nullable=False),
        sa.Column("sha256", sa.Text, nullable=False),
        _time("started_at", nullable=False),
        _time("ended_at", nullable=False),
        sa.Column("seconds", sa.Double, nullable=False),
        sa.Column("load_average", sa.Double, nullable=False),
        sa.Column("error", sa.Text, nullable=False),
        sa.Column("timed_out", sa.Boolean, nullable=False),
        sa.Column("notes", sa.Text, nullable=False),
        sa.Column("restarts", sa.Integer, nullable=False),
        sa.Column("lost", sa.Boolean, nullable=False),
        sa.Column("resume_sha256", sa.Text, nullable=False),
        sa.Column("model", JSONB),
        sa.PrimaryKeyConstraint("id", name="pk_episodes"),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name="fk_episodes_run_id", ondelete="CASCADE"
        ),
        sa.UniqueConstraint("run_id", "agent", "task_id", "attempt", name="uq_episodes_run_id"),
        sa.CheckConstraint("attempt > 0", name="attempt"),
        sa.CheckConstraint("ended_at >= started_at", name="ended_at"),
    )
    op.create_table(
        "events",
        sa.Column("episode_id", sa.BigInteger, nullable=False),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("at", sa.Double, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("field", sa.Text, nullable=False),
        sa.Column("value", sa.JSON),
        sa.Column("load", sa.Integer, nullable=False),
        sa.Column("client_seq", sa.Integer, nullable=False),
        sa.Column("detail", sa.JSON, nullable=False),
        sa.PrimaryKeyConstraint("episode_id", "seq", name="pk_events"),
        sa.ForeignKeyConstraint(
            ["episode_id"], ["episodes.id"], name="fk_events_episode_id", ondelete="CASCADE"
        ),
    )
    op.create_table(
        "verdicts",
        sa.Column("episode_id", sa.BigInteger, nullable=False),
        sa.Column("judge", sa.Text, nullable=False),
        sa.Column("ready", sa.Boolean, nullable=False),
        sa.Column("clean", sa.Boolean, nullable=False),
        sa.Column("accuracy", sa.Double, nullable=False),
        sa.Column("verdict", JSONB, nullable=False),
        _time("made_at", nullable=False, server_default=NOW),
        sa.PrimaryKeyConstraint("episode_id", "judge", name="pk_verdicts"),
        sa.ForeignKeyConstraint(
            ["episode_id"], ["episodes.id"], name="fk_verdicts_episode_id", ondelete="CASCADE"
        ),
    )
    op.create_table(
        "entries",
        sa.Column("run_id", sa.Text, nullable=False),
        sa.Column("judge", sa.Text, nullable=False),
        sa.Column("entry", JSONB, nullable=False),
        _time("made_at", nullable=False, server_default=NOW),
        sa.PrimaryKeyConstraint("run_id", "judge", name="pk_entries"),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name="fk_entries_run_id", ondelete="CASCADE"
        ),
    )


def downgrade() -> None:
    for table in ("entries", "verdicts", "events", "episodes", "runs"):
        op.drop_table(table)
