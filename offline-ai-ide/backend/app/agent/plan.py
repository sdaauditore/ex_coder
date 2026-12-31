"""Structured execution plan dataclasses and parser for PLAN mode."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

StepStatus = Literal["pending", "in_progress", "done", "error", "skipped"]

_PLAN_FENCE_RE = re.compile(r"```plan\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_BULLET_RE = re.compile(r"^\s*(?:\d+\.|[-*])\s+(.+)$", re.MULTILINE)


@dataclass
class PlanStep:
    id: int
    title: str
    detail: str = ""
    target_files: list[str] = field(default_factory=list)
    status: StepStatus = "pending"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ExecutionPlan:
    summary: str
    scope_estimate: str
    affected_files: list[str] = field(default_factory=list)
    steps: list[PlanStep] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    verification: str = ""
    approved: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "scope_estimate": self.scope_estimate,
            "affected_files": list(self.affected_files),
            "steps": [s.to_dict() for s in self.steps],
            "risks": list(self.risks),
            "verification": self.verification,
            "approved": self.approved,
        }


def parse_execution_plan(text: str) -> ExecutionPlan:
    """Parse a structured `````plan`` JSON block, or fall back to extracting bullet steps."""
    match = _PLAN_FENCE_RE.search(text)
    if match:
        try:
            data = json.loads(match.group(1))
            if isinstance(data, dict):
                raw_steps = data.get("steps") or []
                steps: list[PlanStep] = []
                for idx, item in enumerate(raw_steps, start=1):
                    if isinstance(item, str):
                        steps.append(PlanStep(id=idx, title=item.strip()))
                    elif isinstance(item, dict):
                        steps.append(
                            PlanStep(
                                id=int(item.get("id") or idx),
                                title=str(item.get("title") or f"Step {idx}"),
                                detail=str(item.get("detail") or ""),
                                target_files=[str(f) for f in (item.get("target_files") or [])],
                            )
                        )
                return ExecutionPlan(
                    summary=str(data.get("summary") or "Implementation plan"),
                    scope_estimate=str(data.get("scope_estimate") or "unknown"),
                    affected_files=[str(f) for f in (data.get("affected_files") or [])],
                    steps=steps,
                    risks=[str(r) for r in (data.get("risks") or [])],
                    verification=str(data.get("verification") or ""),
                )
        except (json.JSONDecodeError, ValueError, TypeError):
            pass

    # Fallback: extract numbered/bulleted steps cleanly from prose.
    bullet_titles = [m.strip() for m in _BULLET_RE.findall(text) if m.strip()][:12]
    steps = [PlanStep(id=i, title=title) for i, title in enumerate(bullet_titles, start=1)]
    first_para = text.strip().split("\n\n")[0].strip()[:300]
    return ExecutionPlan(
        summary=first_para or "Proposed implementation plan",
        scope_estimate="medium" if len(steps) > 3 else "small",
        steps=steps or [PlanStep(id=1, title="Review task details and apply changes")],
    )
