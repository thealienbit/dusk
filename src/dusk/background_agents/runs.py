"""Records when a background agent ran, and in which session."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select, update

from dusk.db import now_iso, session, transaction
from dusk.db.models import AgentSession, BackgroundAgent, BackgroundAgentRun, Project


@dataclass(frozen=True)
class Run:
    id: int
    agent_id: int
    session_id: str | None
    # The CLI's own conversation is known, so the run can go on after it stopped.
    resumable: bool
    started_at: str
    ended_at: str | None


def latest_runs(project: str) -> dict[int, Run]:
    """The last run of each agent of a project, by the agent's id."""
    latest = select(func.max(BackgroundAgentRun.id)).group_by(BackgroundAgentRun.agent_id)
    with session() as s:
        rows = s.execute(
            select(BackgroundAgentRun, AgentSession)
            .join(BackgroundAgent, BackgroundAgent.id == BackgroundAgentRun.agent_id)
            .join(Project, Project.id == BackgroundAgent.project_id)
            .outerjoin(AgentSession, AgentSession.id == BackgroundAgentRun.session_id)
            .where(Project.slug == project, BackgroundAgentRun.id.in_(latest))
        ).all()
    return {
        run.agent_id: Run(
            id=run.id,
            agent_id=run.agent_id,
            session_id=run.session_id,
            resumable=bool(saved and saved.resumable and saved.cli_session_id),
            started_at=run.started_at,
            ended_at=run.ended_at,
        )
        for run, saved in rows
    }


def session_ids(agent_id: int) -> list[str]:
    """The sessions of all runs of an agent."""
    with session() as s:
        found = s.scalars(select(BackgroundAgentRun.session_id).where(BackgroundAgentRun.agent_id == agent_id))
        return [session_id for session_id in found if session_id]


def start_run(agent_id: int, session_id: str) -> None:
    with transaction() as s:
        s.add(BackgroundAgentRun(agent_id=agent_id, session_id=session_id, started_at=now_iso()))


def continue_run(run_id: int) -> None:
    with transaction() as s:
        s.execute(update(BackgroundAgentRun).where(BackgroundAgentRun.id == run_id).values(ended_at=None))


def end_run(session_id: str) -> None:
    with transaction() as s:
        s.execute(
            update(BackgroundAgentRun)
            .where(BackgroundAgentRun.session_id == session_id, BackgroundAgentRun.ended_at.is_(None))
            .values(ended_at=now_iso())
        )
