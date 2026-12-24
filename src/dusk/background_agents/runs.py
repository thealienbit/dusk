"""Records when a background agent ran, in which session, and what it reported."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Select, func, select, update

from dusk.common.errors import DuskError
from dusk.db import now_iso, session, transaction
from dusk.db.models import AgentSession, BackgroundAgent, BackgroundAgentRun, Project

REPORTS = ("working", "needs_you", "done")
MAX_SUMMARY = 200
PAST_RUNS = 20


@dataclass(frozen=True)
class Run:
    id: int
    agent_id: int
    session_id: str | None
    # The CLI's own conversation is known, so the run can go on after it stopped.
    resumable: bool
    started_at: str
    ended_at: str | None
    # What the agent reported last, if anything
    status: str | None
    summary: str


def latest_runs(project: str) -> dict[int, Run]:
    """The last run of each agent of a project, by the agent's id."""
    latest = select(func.max(BackgroundAgentRun.id)).group_by(BackgroundAgentRun.agent_id)
    with session() as s:
        rows = s.execute(_runs(project).where(BackgroundAgentRun.id.in_(latest))).all()
    return {run.agent_id: _run(run, saved) for run, saved in rows}


def agent_runs(project: str, agent_id: int) -> list[Run]:
    """The newest runs of an agent, the last one first."""
    query = _runs(project).where(BackgroundAgentRun.agent_id == agent_id)
    with session() as s:
        rows = s.execute(query.order_by(BackgroundAgentRun.id.desc()).limit(PAST_RUNS)).all()
    return [_run(run, saved) for run, saved in rows]


def _runs(project: str) -> Select[tuple[BackgroundAgentRun, AgentSession]]:
    return (
        select(BackgroundAgentRun, AgentSession)
        .join(BackgroundAgent, BackgroundAgent.id == BackgroundAgentRun.agent_id)
        .join(Project, Project.id == BackgroundAgent.project_id)
        .outerjoin(AgentSession, AgentSession.id == BackgroundAgentRun.session_id)
        .where(Project.slug == project)
    )


def _run(run: BackgroundAgentRun, saved: AgentSession | None) -> Run:
    return Run(
        id=run.id,
        agent_id=run.agent_id,
        session_id=run.session_id,
        resumable=bool(saved and saved.resumable and saved.cli_session_id),
        started_at=run.started_at,
        ended_at=run.ended_at,
        status=run.status,
        summary=run.summary,
    )


def session_ids(agent_id: int) -> list[str]:
    """The sessions of all runs of an agent."""
    with session() as s:
        found = s.scalars(select(BackgroundAgentRun.session_id).where(BackgroundAgentRun.agent_id == agent_id))
        return [session_id for session_id in found if session_id]


def start_run(agent_id: int, session_id: str) -> None:
    with transaction() as s:
        s.add(BackgroundAgentRun(agent_id=agent_id, session_id=session_id, started_at=now_iso()))


def continue_run(run_id: int) -> None:
    """The run goes on after it stopped. What it reported before no longer counts."""
    with transaction() as s:
        s.execute(
            update(BackgroundAgentRun)
            .where(BackgroundAgentRun.id == run_id)
            .values(ended_at=None, status=None, summary="")
        )


def report_run(session_id: str, status: str, summary: str) -> None:
    """Save what an agent says about its run. It knows the run by its session's id, which no other
    run has, also not in another database."""
    if status not in REPORTS:
        raise DuskError(f"Unknown status '{status}'. Choose one of: {', '.join(REPORTS)}")
    summary = " ".join(summary.split())
    if len(summary) > MAX_SUMMARY:
        summary = summary[: MAX_SUMMARY - 1].rstrip() + "…"
    with transaction() as s:
        changed = s.execute(
            update(BackgroundAgentRun)
            .where(BackgroundAgentRun.session_id == session_id, BackgroundAgentRun.ended_at.is_(None))
            .values(status=status, summary=summary)
        )
    if not changed.rowcount:
        raise DuskError(f"No active run has the id '{session_id}'. Use the one from your instructions")


def end_run(session_id: str) -> None:
    with transaction() as s:
        s.execute(
            update(BackgroundAgentRun)
            .where(BackgroundAgentRun.session_id == session_id, BackgroundAgentRun.ended_at.is_(None))
            .values(ended_at=now_iso())
        )
