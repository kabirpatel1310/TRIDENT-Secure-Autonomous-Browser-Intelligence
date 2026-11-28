
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_id: int = Field(ge=1)
    title: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    dependencies: list[int]
    success_criteria: list[str] = Field(min_length=1)

    @field_validator("title", "objective")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Text must not be blank")
        return value

    @field_validator("success_criteria")
    @classmethod
    def _criteria_not_blank(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("Success criteria must not be blank")
        return value


class ExecutionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective: str = Field(min_length=1)

    @field_validator("objective")
    @classmethod
    def _objective_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Objective must not be blank")
        return value

    summary: str
    assumptions: list[str]
    constraints: list[str]
    missing_information: list[str]
    clarification_question: str | None = Field(default=None, max_length=240)
    steps: list[PlanStep] = Field(max_length=12)

    @model_validator(mode="after")
    def validate_plan(self):
        if self.clarification_question is not None:
            if self.steps or not self.clarification_question.strip().endswith("?"):
                raise ValueError("Clarification requires one specific question and zero steps")
        elif not self.steps:
            raise ValueError("A plan requires at least one step")
        completed_ids = set()

        for step in self.steps:
            if step.step_id in completed_ids:
                raise ValueError("Duplicate step ID")

            if not set(step.dependencies).issubset(completed_ids):
                raise ValueError(
                    f"Invalid dependencies for step {step.step_id}"
                )

            completed_ids.add(step.step_id)

        return self
