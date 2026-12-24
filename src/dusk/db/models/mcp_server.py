"""An MCP server the user approved for a project, and the tools it had when Dusk last connected."""

from __future__ import annotations

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from dusk.db.models.base import Base


class McpServer(Base):
    __tablename__ = "mcp_servers"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(primary_key=True)
    # Which settings were approved. If `_meta/mcp.yaml` has others, they need a new approval.
    fingerprint: Mapped[str]
    tools: Mapped[str]  # JSON, as the server describes them
    instructions: Mapped[str] = mapped_column(default="", server_default="")
    approved_at: Mapped[str]
    checked_at: Mapped[str]
