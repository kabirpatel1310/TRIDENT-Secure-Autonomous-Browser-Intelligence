"""Loads and validates the warranty skill YAML against the code-defined scope ceiling."""
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from ..contracts import EvidenceKind, Goal, ObjectiveKind
from .scope import kind_permitted

SKILLS_DIR = Path(__file__).resolve().parent / "skills"


class MilestoneText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    objective: str
    expected_evidence: list[EvidenceKind]


class Skill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    description: str
    supported_goals: list[Goal]
    goals: dict[Goal, list[ObjectiveKind]]
    optional_milestones: list[ObjectiveKind] = []
    implemented_capabilities: list[ObjectiveKind]
    milestone_text: dict[ObjectiveKind, MilestoneText]
    required_facts: dict[ObjectiveKind, list[str]]
    fact_questions: dict[str, str]

    @model_validator(mode="after")
    def _check(self):
        for goal, kinds in self.goals.items():
            for kind in kinds:
                if not kind_permitted(goal, kind):
                    raise ValueError(f"Skill grants {kind} to goal {goal}, which scope.py forbids")
                if kind not in self.milestone_text:
                    raise ValueError(f"Missing milestone text for {kind}")
        for facts in self.required_facts.values():
            for fact in facts:
                if fact not in self.fact_questions:
                    raise ValueError(f"No question defined for fact {fact}")
        return self


def load_skill(name: str, directory: Path | None = None) -> Skill:
    with open((directory or SKILLS_DIR) / f"{name}.yaml", encoding="utf-8") as fh:
        return Skill.model_validate(yaml.safe_load(fh))
