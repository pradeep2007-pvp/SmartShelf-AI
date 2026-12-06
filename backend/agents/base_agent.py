"""Base agent contract for upcoming SmartShelf AI agentic expiry workflows."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AgentMetadata:
    """Describes an autonomous monitoring or recommendation agent."""

    name: str
    role: str
    version: str = "0.1.0"


class BaseSmartShelfAgent:
    """Shared base class for SmartShelf AI backend agents."""

    metadata = AgentMetadata(
        name="SmartShelfBaseAgent",
        role="Product expiry monitoring and safe mitigation guardrails",
    )

    def describe(self) -> dict[str, str]:
        """Returns agent metadata for diagnostics and future orchestration."""
        return {
            "name": self.metadata.name,
            "role": self.metadata.role,
            "version": self.metadata.version,
        }
