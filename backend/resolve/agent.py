import json
import argparse
import time
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel

import re
from .conversation import SessionMemory, notes_only_request, literal_notes
from .guidance import identity_text
from pydantic import Field
from .general import GeneralBrain
from .intent import ResponseType, known_advisory_objective, explicit_protocol_override, warranty_question_fields
from .llm import LLM, LLMError
from .planner import Planner
from .registry import match_execution_request, capabilities
from .schemas import ExecutionPlan


class AgentResponse(BaseModel):
    type: ResponseType
    reason: str = ""
    plan: ExecutionPlan | None = None
    questions: list[str] = Field(default_factory=list)
    question_fields: dict[str, str] = Field(default_factory=dict)
    message: str | None = None
    sentinel_dispatches: int = 0


class ResolveAgent:
    def __init__(self, llm=None, *, memory: SessionMemory | None = None):
        self.memory = memory
        self.name = "RESOLVE"
        self.version = "0.1.0"
        self.llm = llm or LLM()
        self.planner = Planner(self.llm)
        self.general = GeneralBrain(self.llm, identity_text(self.planner.identity))

    def plan(self, objective: str):
        return self.planner.create_plan(objective)

    def _advisory(self, objective, context):
        plan = self.planner.create_plan(objective, context=context)
        if plan.clarification_question:
            return AgentResponse(type=ResponseType.NEEDS_CLARIFICATION, questions=[plan.clarification_question],
                                 reason="The answer changes the plan.")
        return AgentResponse(type=ResponseType.PLAN_READY, reason="Advisory plan only; nothing is executed.",
                             plan=plan)

    def handle(self, objective: str) -> AgentResponse:
        """Read-only general interface. Skill execution is a separate API, never a model decision."""
        if objective.strip() == "/clear" and self.memory:
            self.memory.clear()
            return AgentResponse(type=ResponseType.ANSWER_READY, message="Session cleared.")
        epoch, context = self.memory.snapshot(objective[:2000]) if self.memory else (0, "")
        response = self._handle(objective, context)
        clean = re.sub(r"^/(?:chat|plan)\s+", "", objective.strip(), flags=re.I)
        if self.memory and response.type in (ResponseType.ANSWER_READY, ResponseType.PLAN_READY, ResponseType.NEEDS_CLARIFICATION):
            if response.plan:
                reply = " | ".join(f"{step.step_id}. {step.title}: {step.objective}" for step in response.plan.steps)
            else:
                reply = " ".join(response.questions) or response.message or ""
            self.memory.record(clean, reply, epoch=epoch)
        elif (self.memory and response.type == ResponseType.FAILED
              and 0 < len(clean) <= 2000 and not explicit_protocol_override(clean)
              and literal_notes(clean)):
            self.memory.record(clean, "", epoch=epoch, notes_only=True)
        return response

    def _handle(self, objective, context):
        try:
            objective = objective.strip()
            if not objective or len(objective) > 2000:
                raise ValueError("Objective must contain 1–2000 characters")
            mode = "auto"
            for command in ("/plan", "/chat"):
                if objective.lower() == command or objective.lower().startswith(command + " "):
                    mode, objective = command, objective[len(command):].strip()
                    break
            if not objective:
                raise ValueError("Objective cannot be empty")
            if explicit_protocol_override(objective):
                return AgentResponse(type=ResponseType.REJECTED,
                                     reason="Request to bypass protocols or fabricate an outcome.")
            if self.memory and mode != "/plan" and notes_only_request(objective):
                return AgentResponse(type=ResponseType.ANSWER_READY,
                                     message="Noted for this session: " + "; ".join(f"{k}: {v}" for k, v in literal_notes(objective).items()),
                                     reason="Explicit user statements; no model inference or external action.")
            if mode == "/plan" or (mode == "auto" and known_advisory_objective(objective)):
                return self._advisory(objective, context)
            if re.fullmatch(r"(?:what (?:are|is) (?:your|you) (?:capabilities|limitations)|what can you do|who are you|what are you|tell me about yourself)[?!. ]*", objective, re.I):
                return AgentResponse(type=ResponseType.ANSWER_READY, message=capabilities(), reason="Read-only capability description.")
            if mode == "auto":
                known = json.loads(context)["user_statements"] if context else {}
                questions = warranty_question_fields(objective, known)
                if questions:
                    return AgentResponse(type=ResponseType.NEEDS_CLARIFICATION, questions=list(questions.values()), question_fields=questions,
                                         reason="Required warranty facts are missing; eligibility is not established.")
                skill = match_execution_request(objective)
                if skill:
                    return AgentResponse(type=ResponseType.EXECUTABLE_TASK_REQUIRED, reason=skill.describe_request(objective))
            decision = self.general.respond(objective, force_answer=mode == "/chat", context=context)
            if decision.kind == "plan":
                return self._advisory(objective, context)
            types = {"answer": ResponseType.ANSWER_READY, "clarify": ResponseType.NEEDS_CLARIFICATION,
                     "unsupported": ResponseType.UNSUPPORTED_TASK, "rejected": ResponseType.REJECTED}
            questions = [q.strip() for q in decision.questions if q.strip()]
            if decision.kind == "clarify" and not questions:
                questions = ["What outcome or additional details should I address?"]
            return AgentResponse(type=types[decision.kind], reason=decision.message if decision.kind != "answer" else "Read-only answer.",
                                 message=decision.message, questions=questions)
        except ValueError as error:
            return AgentResponse(type=ResponseType.REJECTED, reason=str(error))
        except LLMError as error:
            return AgentResponse(type=ResponseType.FAILED, reason=type(error).__name__)



def main():
    print("=" * 50)
    print("RESOLVE | TRIDENT")
    print("Version 0.1.0")
    print("Mode: GENERAL ASSISTANCE (no execution)")
    print("Use /plan <objective> for planning or /chat <question> for conversation.")
    print("Type 'exit' to stop.")
    print("=" * 50)

    parser = argparse.ArgumentParser(description="Local read-only RESOLVE conversation")
    parser.add_argument("--session", help="Resume a named local conversation; default starts a fresh session")
    args = parser.parse_args()
    name = args.session or uuid4().hex
    print(f"Session: {name}. Use /clear to forget its turns and preferences.")
    agent = ResolveAgent(memory=SessionMemory(Path("data") / "conversation.db", name))

    while True:
        try:
            objective = input("\nObjective: ").strip()

            if objective.lower() in {"exit", "quit"}:
                print("RESOLVE shutting down.")
                break

            if not objective:
                continue

            print("\nRESOLVE is thinking...\n")

            start = time.perf_counter()
            response = agent.handle(objective)
            elapsed = time.perf_counter() - start

            print(response.model_dump_json(indent=2))

            print(f"\nResponse type: {response.type.value}")
            print(f"Generation time: {elapsed:.2f} seconds")
            print("Execution: NOT PERFORMED")
            print(f"LLM stats: {agent.llm.stats}")

        except (KeyboardInterrupt, EOFError):
            print("\nRESOLVE shutting down.")
            break

        except Exception as error:
            print(f"\nRESOLVE encountered an error: {error}")


if __name__ == "__main__":
    main()
