
from pathlib import Path
import json
import re
from functools import lru_cache
from pydantic import create_model, Field

import yaml

from .conversation import with_context
from .guidance import identity_text
from .llm import LLM
from .schemas import ExecutionPlan, PlanStep


CONFIG_DIR = Path(__file__).resolve().parent / "config"


_DAY_COUNTS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")


@lru_cache(maxsize=12)
def daily_schema(count):
    """For short explicit daily schedules, constrain generation before spending tokens."""
    return create_model("ExecutionPlan", __base__=ExecutionPlan,
                        steps=(list[PlanStep], Field(min_length=count, max_length=count)))


def requested_days(text):
    if not re.search(r"\b(schedule|itinerary|plan)\b", text, re.I):
        return None
    pattern = r"\b(\d{1,2}|" + "|".join(_DAY_COUNTS) + r")[ -]day\b"
    match = re.search(pattern, text.lower())
    if match:
        value = match[1]
        n = int(value) if value.isdigit() else _DAY_COUNTS.index(value) + 1
        if 1 <= n <= 12:
            return n
    return None


class Planner:
    def __init__(self, llm=None):
        self.llm = llm or LLM()

        with open(
            CONFIG_DIR / "agent.yaml",
            encoding="utf-8"
        ) as file:
            self.identity = yaml.safe_load(file)

    def build_system_prompt(self):
        return identity_text(self.identity) + """
Produce the requested artifact now. A schedule assigns activities to each requested unit of time.
A roadmap names milestones and concrete practice. Each step gives the actual activity and a
measurable result, not instructions to design the artifact. Prioritize the user's constraints.
Number steps; list only direct prerequisites. Independent steps have no dependencies.
Use empty assumptions unless the user explicitly invites a hypothetical. Put unknowns in
missing_information. Suggested dates or priorities belong in recommendations within the steps.
If the request has multiple plausible interpretations that lead to materially different plans,
return clarification_question with a specific choice and zero steps. Otherwise return the plan.
Keep titles and criteria brief. All plans are advisory.
"""

    def create_plan(self, objective: str, *, context: str = "") -> ExecutionPlan:
        objective = objective.strip()

        if not objective:
            raise ValueError("Objective cannot be empty")

        if len(objective) > 2000:
            raise ValueError("Objective is too long")

        days = requested_days(objective)
        # Clarification is still possible for an ambiguous dated objective; use the normal
        # schema unless the user explicitly requested a per-day allocation.
        schema = ExecutionPlan
        prompt = self.build_system_prompt()
        if days and re.search(r"\b(daily|per day|each day)\b", objective, re.I):
            prompt += f" Give {days} concrete day entries, in calendar order, one per step."
            schema = daily_schema(days)
        plan = self.llm.generate(
            system_prompt=prompt,
            user_prompt=with_context(objective, context),
            schema=schema
        )
        sources = [objective]
        if context:
            history = json.loads(context)
            sources.extend(t["user"] for t in history["previous_turns"])
            sources.extend(history["user_statements"].values())
        def grounded(value):
            quote = " ".join(value.casefold().split())
            return bool(quote) and any(quote in " ".join(src.casefold().split()) for src in sources)
        # Personal constraints and hypotheses must be traceable to user text.
        # Suggestions belong in step content, which remains explicitly advisory.
        plan = plan.model_copy(update={"objective": objective,
            "constraints": [v for v in plan.constraints if grounded(v)],
            "assumptions": [v for v in plan.assumptions if grounded(v)]})
        return reduce_dependencies(plan)


def reduce_dependencies(plan: ExecutionPlan) -> ExecutionPlan:
    """Deterministic transitive reduction: drop a dependency already implied through another dependency."""
    deps = {step.step_id: set(step.dependencies) for step in plan.steps}
    reach: dict[int, set[int]] = {}
    for step in plan.steps:  # steps only depend on earlier steps, so one forward pass suffices
        r: set[int] = set()
        for d in deps[step.step_id]:
            r |= {d} | reach[d]
        reach[step.step_id] = r
    steps = []
    for step in plan.steps:
        keep = [d for d in sorted(deps[step.step_id])
                if not any(d in reach[o] for o in deps[step.step_id] if o != d)]
        steps.append(PlanStep(**{**step.model_dump(), "dependencies": keep}))
    return ExecutionPlan(**{**plan.model_dump(), "steps": steps})
